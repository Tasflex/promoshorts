"""Narration: ElevenLabs when ELEVENLABS_API_KEY is set, else a free local voice:
macOS `say`, or `espeak-ng` on Linux (apt install espeak-ng).

Every line is cached by a hash of (voice, model, text), so re-renders after edits only pay for changed lines.
"""
import hashlib
import json
import os
import shutil
import subprocess
import urllib.parse
import urllib.request
import wave

import numpy as np

RATE = 24000
MODEL = os.environ.get('ELEVEN_MODEL', 'eleven_multilingual_v2')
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


def line(text, voice='Brian', prev='', nxt='', free=False):
    """Return int16 mono PCM at RATE for one narration line, and the characters billed (0 if cached/free)."""
    key = None if free else os.environ.get('ELEVENLABS_API_KEY')
    d = cache_dir()
    if key:
        vid = voice_id(voice, key)
        h = hashlib.md5(('11|' + vid + MODEL + text).encode()).hexdigest()[:16]
        path = os.path.join(d, h + '.pcm')
        billed = 0
        if not os.path.exists(path):
            body = {'text': text, 'model_id': MODEL, 'previous_text': prev, 'next_text': nxt,
                    'voice_settings': {'stability': 0.5, 'similarity_boost': 0.8, 'style': 0.15, 'use_speaker_boost': True}}
            pcm = _eleven('/v1/text-to-speech/%s?output_format=pcm_%d' % (vid, RATE), key, 'POST', body)
            with open(path + '.tmp', 'wb') as f:
                f.write(pcm)
            os.replace(path + '.tmp', path)
            billed = len(text)
        return np.frombuffer(open(path, 'rb').read(), dtype=np.int16), billed
    if shutil.which('say'):
        say_voice = os.environ.get('SAY_VOICE', 'Daniel')
        h = hashlib.md5(('say|' + say_voice + text).encode()).hexdigest()[:16]
        path = os.path.join(d, h + '.wav')
        if not os.path.exists(path):
            subprocess.run(['say', '-v', say_voice, '-r', '175', '--file-format=WAVE',
                            '--data-format=LEI16@%d' % RATE, '-o', path, text], check=True)
        return _read_wav(path), 0
    exe = shutil.which('espeak-ng') or shutil.which('espeak')
    if not exe:
        raise RuntimeError('No voice available: set ELEVENLABS_API_KEY or install espeak-ng')
    ev = os.environ.get('ESPEAK_VOICE', 'en-us')
    h = hashlib.md5(('espeak|' + ev + text).encode()).hexdigest()[:16]
    path = os.path.join(d, h + '.wav')
    if not os.path.exists(path):
        subprocess.run([exe, '-v', ev, '-s', '160', '-w', path + '.tmp.wav', text], check=True)
        os.replace(path + '.tmp.wav', path)
    return _read_wav(path), 0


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
