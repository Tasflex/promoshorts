"""Narration. Pick a voice service with TTS_PROVIDER, or leave it on `auto` to use the first one whose key is set:
ElevenLabs, OpenAI, Google Cloud Text-to-Speech, Azure Speech, Deepgram. With none (or TTS_PROVIDER=local) a free
local voice is used: macOS `say`, or `espeak-ng` on Linux (apt install espeak-ng).

Every line is cached by a hash of (voice, model, text), so re-renders after edits only pay for changed lines.
"""
import base64
import hashlib
import json
import os
import shutil
import subprocess
import time
import re
import urllib.error
import urllib.parse
import urllib.request
import wave
from xml.sax.saxutils import escape

import numpy as np

RATE = 24000
MODEL = 'eleven_multilingual_v2'      # ElevenLabs default; ELEVEN_MODEL picks another


def eleven_model():
    return os.environ.get('ELEVEN_MODEL', '').strip() or MODEL
_voice_ids = {}


def cache_dir():
    d = os.environ.get('AUDIO_CACHE') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                      'data', 'audio')
    os.makedirs(d, exist_ok=True)
    return d


def _eleven(path, key, method='GET', body=None):
    req = urllib.request.Request('https://api.elevenlabs.io' + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={'xi-api-key': key, 'Content-Type': 'application/json',
                                          'User-Agent': 'promo-shorts'})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def voice_id(name, key):
    if name in _voice_ids:
        return _voice_ids[name]
    voices = json.loads(_eleven('/v1/voices', key))['voices']
    pick = [v for v in voices if v['name'].lower().startswith(name.lower())] or voices
    _voice_ids[name] = pick[0]['voice_id']
    return _voice_ids[name]


# ElevenLabs premade voices offered in the editor: (name, short description)
VOICES = [
    ('Brian', 'Deep, calm American man'), ('George', 'Warm British storyteller'), ('Eric', 'Smooth, trustworthy man'),
    ('Liam', 'Energetic young creator'), ('Charlie', 'Upbeat Australian man'), ('Sarah', 'Confident, reassuring woman'),
    ('Jessica', 'Playful, bright woman'), ('Laura', 'Quirky, enthusiastic woman'), ('Alice', 'Clear British educator'),
    ('Matilda', 'Friendly, professional woman'),
]
VOICE_NAMES = [v for v, _ in VOICES]


def sample(name):
    """Path to an MP3 sample of a voice (ElevenLabs' own preview clip, downloaded once; costs no characters)."""
    if name not in VOICE_NAMES:
        return None
    d = os.path.join(cache_dir(), 'samples')
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, name + '.mp3')
    if os.path.exists(path):
        return path
    key = os.environ.get('ELEVENLABS_API_KEY')
    if not key:
        return None
    voices = json.loads(_eleven('/v1/voices', key))['voices']
    v = next((v for v in voices if v['name'].lower().startswith(name.lower())), None)
    url = (v or {}).get('preview_url') or ''
    host = urllib.parse.urlparse(url).hostname or ''
    if not (url.startswith('https://') and (host.endswith('.googleapis.com') or host.endswith('elevenlabs.io'))):
        return None
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'promo-shorts'}), timeout=30) as r:
        data = r.read(5_000_000)
    with open(path + '.tmp', 'wb') as f:
        f.write(data)
    os.replace(path + '.tmp', path)
    return path


# name -> (label, key variable(s), voice variable, default voice or '' to pick from the live list)
PROVIDERS = {
    'elevenlabs': ('ElevenLabs', ('ELEVENLABS_API_KEY',), '', 'pick in the editor'),
    'openai': ('OpenAI', ('OPENAI_API_KEY',), 'OPENAI_VOICE', 'alloy'),
    'google': ('Google Cloud', ('GOOGLE_TTS_API_KEY',), 'GOOGLE_VOICE', ''),
    'azure': ('Azure Speech', ('AZURE_SPEECH_KEY', 'AZURE_SPEECH_REGION'), 'AZURE_VOICE', 'en-US-AndrewNeural'),
    'deepgram': ('Deepgram', ('DEEPGRAM_API_KEY',), 'DEEPGRAM_VOICE', 'aura-2-thalia-en'),
}
OPENAI_VOICES = ['alloy', 'ash', 'ballad', 'cedar', 'coral', 'echo', 'fable', 'marin', 'nova', 'onyx', 'sage', 'shimmer', 'verse']


def has_key(name):
    return all(os.environ.get(v, '').strip() for v in PROVIDERS[name][1])


_has = has_key


def provider():
    """The voice service to use, or None for the free local voice."""
    want = os.environ.get('TTS_PROVIDER', 'auto').strip().lower() or 'auto'
    if want == 'local':
        return None
    if want != 'auto':
        if want not in PROVIDERS:
            raise ValueError('TTS_PROVIDER must be auto, local or one of: ' + ', '.join(PROVIDERS))
        return want if has_key(want) else None
    return next((p for p in PROVIDERS if has_key(p)), None)


def language():
    return (os.environ.get('TTS_LANGUAGE', '') or os.environ.get('GOOGLE_TTS_LANGUAGE', '')).strip() or 'en-US'


def _get(url, headers):
    req = urllib.request.Request(url, headers=dict({'User-Agent': 'promo-shorts'}, **headers))
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


_opts = {}


def options(name):
    """Live choices for a voice service: {'voices': [...], 'models': [...], 'error': ''}. Cached for 10 minutes."""
    env = lambda k: os.environ.get(k, '').strip()  # noqa: E731
    ck = (name, language(), hash(tuple(env(v) for v in PROVIDERS[name][1])))
    hit = _opts.get(ck)
    if hit and time.time() - hit[0] < (600 if not hit[1]['error'] else 60):
        return hit[1]
    out = {'voices': [], 'models': [], 'error': ''}
    try:
        if name == 'elevenlabs':
            k = {'xi-api-key': env('ELEVENLABS_API_KEY')}
            out['voices'] = sorted(v['name'] for v in _get('https://api.elevenlabs.io/v1/voices', k).get('voices', []))
            out['models'] = [m['model_id'] for m in _get('https://api.elevenlabs.io/v1/models', k)
                             if m.get('can_do_text_to_speech')]
        elif name == 'openai':
            rows = _get('https://api.openai.com/v1/models', {'Authorization': 'Bearer ' + env('OPENAI_API_KEY')}).get('data', [])
            out['models'] = sorted((m['id'] for m in rows if 'tts' in m.get('id', '')), key=_tts_rank, reverse=True)
            out['voices'] = list(OPENAI_VOICES)
        elif name == 'google':
            rows = _get('https://texttospeech.googleapis.com/v1/voices?' + urllib.parse.urlencode({'languageCode': language()}),
                        {'X-Goog-Api-Key': env('GOOGLE_TTS_API_KEY')}).get('voices', [])
            out['voices'] = sorted((v['name'] for v in rows), key=lambda n: ('Chirp3-HD' not in n, 'Chirp' not in n, n))
        elif name == 'azure':
            region = _azure_region()
            rows = _get('https://%s.tts.speech.microsoft.com/cognitiveservices/voices/list' % region,
                        {'Ocp-Apim-Subscription-Key': env('AZURE_SPEECH_KEY')})
            lang = language().split('-')[0].lower()
            out['voices'] = sorted(v['ShortName'] for v in rows if str(v.get('Locale', '')).lower().startswith(lang))
        elif name == 'deepgram':
            rows = _get('https://api.deepgram.com/v1/models', {'Authorization': 'Token ' + env('DEEPGRAM_API_KEY')}).get('tts', [])
            lang = language().split('-')[0].lower()
            out['voices'] = sorted({m.get('canonical_name') for m in rows if m.get('canonical_name')
                                    and any(str(x).lower().startswith(lang) for x in (m.get('languages') or [lang]))})
    except urllib.error.HTTPError as e:
        out['error'] = 'HTTP %d%s' % (e.code, ' (check the key)' if e.code in (401, 403) else '')
    except Exception as e:  # offline, DNS, unexpected reply
        out['error'] = type(e).__name__
    _opts[ck] = (time.time(), out)
    return out


def _tts_rank(mid):
    """Newer speech models first: gpt-*-tts over tts-1-hd over tts-1, undated aliases over snapshots."""
    return ('gpt' in mid, 'hd' in mid, re.sub(r'\D', '', mid.split('-20')[0]), not re.search(r'20\d{2}', mid))


def openai_tts_model():
    chosen = os.environ.get('OPENAI_TTS_MODEL', '').strip()
    if chosen:
        return chosen
    models = options('openai')['models']
    return models[0] if models else 'gpt-4o-mini-tts'


def voice_name(name):
    """The voice for a service: the user's choice, else the default, else the best of the live list."""
    var, default = PROVIDERS[name][2], PROVIDERS[name][3]
    if not var:
        return ''
    chosen = os.environ.get(var, '').strip() or default
    if chosen:
        return chosen
    voices = options(name)['voices']
    if not voices:
        raise RuntimeError('Could not list %s voices (%s): choose a voice in Settings.' % (PROVIDERS[name][0], options(name)['error']))
    return voices[0]


def describe():
    """('OpenAI', 'alloy') for the active voice service, or None for the local voice. Never raises for a missing voice."""
    p = provider()
    if not p:
        return None
    try:
        return PROVIDERS[p][0], voice_name(p) or PROVIDERS[p][3]
    except RuntimeError:
        return PROVIDERS[p][0], 'no voice yet: choose one in Settings'


def _azure_region():
    region = os.environ.get('AZURE_SPEECH_REGION', '').strip().lower()
    if not re.fullmatch(r'[a-z0-9]+', region):
        raise RuntimeError('AZURE_SPEECH_REGION should look like eastus or westeurope')
    return region


def _post(url, body, headers, label):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method='POST', headers=dict({'User-Agent': 'promo-shorts'}, **headers))
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError('%s returned HTTP %d: %s' % (label, e.code, e.read(300).decode('utf-8', 'replace'))) from None


def _synth(name, text, voice, prev, nxt):
    """Raw int16 mono PCM at RATE from a voice service."""
    env = os.environ.get
    if name == 'elevenlabs':
        body = {'text': text, 'model_id': eleven_model(), 'previous_text': prev, 'next_text': nxt,
                'voice_settings': {'stability': 0.5, 'similarity_boost': 0.8, 'style': 0.15, 'use_speaker_boost': True}}
        return _eleven('/v1/text-to-speech/%s?output_format=pcm_%d' % (voice, RATE), env('ELEVENLABS_API_KEY'), 'POST', body)
    if name == 'openai':   # response_format pcm is 24 kHz, 16-bit, mono
        body = {'model': openai_tts_model(), 'voice': voice, 'input': text, 'response_format': 'pcm'}
        if env('OPENAI_TTS_INSTRUCTIONS'):
            body['instructions'] = env('OPENAI_TTS_INSTRUCTIONS')
        return _post('https://api.openai.com/v1/audio/speech', body,
                     {'Authorization': 'Bearer ' + env('OPENAI_API_KEY'), 'Content-Type': 'application/json'}, 'OpenAI')
    if name == 'google':
        lang = '-'.join(voice.split('-')[:2]) if re.match(r'^[a-z]{2,3}-[A-Z]{2}-', voice) else language()
        body = {'input': {'text': text}, 'voice': {'languageCode': lang, 'name': voice},
                'audioConfig': {'audioEncoding': 'LINEAR16', 'sampleRateHertz': RATE}}
        out = json.loads(_post('https://texttospeech.googleapis.com/v1/text:synthesize', body,
                               {'X-Goog-Api-Key': env('GOOGLE_TTS_API_KEY'), 'Content-Type': 'application/json'}, 'Google'))
        wav = base64.b64decode(out['audioContent'])
        return wav[44:] if wav[:4] == b'RIFF' else wav          # LINEAR16 comes back as a WAV file
    if name == 'azure':
        region = _azure_region()
        ssml = ("<speak version='1.0' xml:lang='%s'><voice name='%s'>%s</voice></speak>"
                % (escape(language(), {"'": '&apos;'}), escape(voice, {"'": '&apos;'}), escape(text)))
        return _post('https://%s.tts.speech.microsoft.com/cognitiveservices/v1' % region, ssml.encode(),
                     {'Ocp-Apim-Subscription-Key': env('AZURE_SPEECH_KEY'), 'Content-Type': 'application/ssml+xml',
                      'X-Microsoft-OutputFormat': 'raw-24khz-16bit-mono-pcm'}, 'Azure')
    if name == 'deepgram':
        q = urllib.parse.urlencode({'model': voice, 'encoding': 'linear16', 'sample_rate': RATE, 'container': 'none'})
        return _post('https://api.deepgram.com/v1/speak?' + q, {'text': text},
                     {'Authorization': 'Token ' + env('DEEPGRAM_API_KEY'), 'Content-Type': 'application/json'}, 'Deepgram')
    raise ValueError(name)


def line(text, voice='Brian', prev='', nxt='', free=False):
    """Return int16 mono PCM at RATE for one narration line, and the characters billed (0 if cached/free).
    `voice` is the ElevenLabs voice picked in the editor; other services use their *_VOICE setting."""
    name = None if free else provider()
    d = cache_dir()
    if name:
        if name == 'elevenlabs':
            vid, tag = voice_id(voice, os.environ['ELEVENLABS_API_KEY']), '11|'
            h = hashlib.md5((tag + vid + eleven_model() + text).encode()).hexdigest()[:16]   # same cache names as before
        else:
            vid = voice_name(name)
            h = hashlib.md5(('%s|%s|%s|%s' % (name, vid, openai_tts_model() if name == 'openai' else '',
                                              text)).encode()).hexdigest()[:16]
        path = os.path.join(d, h + '.pcm')
        billed = 0
        if not os.path.exists(path):
            pcm = _synth(name, text, vid, prev, nxt)
            pcm = pcm[:len(pcm) // 2 * 2]
            with open(path + '.tmp', 'wb') as f:
                f.write(pcm)
            os.replace(path + '.tmp', path)
            billed = len(text)
        with open(path, 'rb') as f:
            return np.frombuffer(f.read(), dtype=np.int16), billed
    return _local(text, d), 0


def _local(text, d):
    if shutil.which('say'):
        say_voice = os.environ.get('SAY_VOICE', 'Daniel')
        h = hashlib.md5(('say|' + say_voice + text).encode()).hexdigest()[:16]
        path = os.path.join(d, h + '.wav')
        if not os.path.exists(path):
            subprocess.run(['say', '-v', say_voice, '-r', '175', '--file-format=WAVE',
                            '--data-format=LEI16@%d' % RATE, '-o', path, text], check=True)
        return _read_wav(path)
    exe = shutil.which('espeak-ng') or shutil.which('espeak')
    if not exe:
        raise RuntimeError('No voice available: set a voice service key (see .env.example) or install espeak-ng')
    ev = os.environ.get('ESPEAK_VOICE', 'en-us')
    h = hashlib.md5(('espeak|' + ev + text).encode()).hexdigest()[:16]
    path = os.path.join(d, h + '.wav')
    if not os.path.exists(path):
        subprocess.run([exe, '-v', ev, '-s', '160', '-w', path + '.tmp.wav', text], check=True)
        os.replace(path + '.tmp.wav', path)
    return _read_wav(path)


def _read_wav(path):
    """Read a 16-bit mono/stereo WAV and resample it to RATE."""
    with wave.open(path) as w:
        rate, ch = w.getframerate(), w.getnchannels()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(axis=1).astype(np.int16)
    if rate != RATE and len(pcm):
        n = int(len(pcm) * RATE / rate)
        pcm = np.interp(np.linspace(0, len(pcm) - 1, n), np.arange(len(pcm)), pcm).astype(np.int16)
    return pcm


def estimate_seconds(text):
    return max(1.2, len(text.split()) / 2.6)
