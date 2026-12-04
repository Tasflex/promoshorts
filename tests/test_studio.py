"""Run: .venv/bin/python -m unittest discover tests"""
import json
import os
import re
import tempfile
import unittest

os.environ['DATA_DIR'] = tempfile.mkdtemp()
os.environ['AUDIO_CACHE'] = tempfile.mkdtemp()
for _k in ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'OPENAI_API_KEY', 'GEMINI_API_KEY', 'MISTRAL_API_KEY', 'GROQ_API_KEY',
           'DEEPSEEK_API_KEY', 'OPENROUTER_API_KEY', 'ELEVENLABS_API_KEY', 'GOOGLE_TTS_API_KEY', 'AZURE_SPEECH_KEY',
           'AZURE_SPEECH_REGION', 'DEEPGRAM_API_KEY', 'LLM_PROVIDER', 'TTS_PROVIDER', 'LLM_MODEL', 'LLM_BASE_URL'):
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402

import base64  # noqa: E402
import io  # noqa: E402
import struct  # noqa: E402
from unittest import mock  # noqa: E402

from engine import tts  # noqa: E402
from pipeline import editor, llm, planner  # noqa: E402
from pipeline.scrape import UnsafeURL, check_url  # noqa: E402
from studio import db, main, worker  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = next(p for p in (os.path.join(up, 'examples', 'demo', 'ledgerly.json')   # public repo, or oss/ in the hosted one
                         for up in (os.path.dirname(HERE), os.path.dirname(os.path.dirname(HERE)))) if os.path.exists(p))
db.init()


def demo():
    with open(DEMO, encoding='utf-8') as f:
        return f.read()


class Safety(unittest.TestCase):
    def test_private_addresses_blocked(self):
        for url in ('http://127.0.0.1/', 'http://localhost:8000/', 'http://10.0.0.5/', 'http://169.254.169.254/'):
            with self.assertRaises(UnsafeURL):
                check_url(url)


class Editor(unittest.TestCase):
    def test_form_round_trip_and_actions(self):
        plan = editor.load_plan(demo())
        n = len(plan['beats'])
        form = {'brand_name': ' Ledgerly ', 'brand_accent': '#12ab34', 'brand_bg': 'red', 'highlight': 'tax, time',
                'beat_count': str(n)}
        for i, b in enumerate(plan['beats']):
            form['beat-%d-template' % i] = b['template']
            form['beat-%d-say' % i] = b['say']
        plan = editor.plan_from_form(form, plan)
        self.assertEqual((plan['brand']['name'], plan['brand']['accent'], plan['highlight']), ('Ledgerly', '#12AB34', ['tax', 'time']))
        editor.apply_action(plan, 'add', 'checklist')
        self.assertEqual(len(plan['beats']), n + 1)
        self.assertEqual(editor.apply_action(plan, 'delete:0'), '#beat-0')
        self.assertEqual(len(plan['beats']), n)


class Studio(unittest.TestCase):
    def setUp(self):
        worker.start = lambda: None
        self.planned, self.queued = [], []
        worker.plan_project = lambda pid: self.planned.append(pid)
        worker.enqueue = lambda: self.queued.append(1)
        self.c = TestClient(main.app, base_url='http://localhost')

    def csrf(self, path='/dashboard'):
        return re.search(r'name="csrf" value="([^"]+)"', self.c.get(path).text).group(1)

    def test_no_login_and_key_hints(self):
        r = self.c.get('/', follow_redirects=False)
        self.assertEqual(r.headers['location'], '/dashboard')
        html = self.c.get('/dashboard').text
        self.assertIn('Make your first video', html)
        for hint in ('ANTHROPIC_API_KEY', 'OPENAI_API_KEY', 'GEMINI_API_KEY', 'ELEVENLABS_API_KEY', 'Deepgram'):
            self.assertIn(hint, html)
        with mock.patch.dict(os.environ, {'GROQ_API_KEY': 'g', 'DEEPGRAM_API_KEY': 'd'}):
            html = self.c.get('/dashboard').text
            self.assertIn('Groq', html)
            self.assertIn('aura-2-thalia-en', html)
            self.assertNotIn('GEMINI_API_KEY', html)
        with mock.patch.dict(os.environ, {'LLM_PROVIDER': 'nope'}):
            self.assertIn('LLM_PROVIDER must be', self.c.get('/dashboard').text)

    def test_only_local_host_names(self):
        other = TestClient(main.app, base_url='http://evil.test')
        self.assertEqual(other.get('/dashboard').status_code, 400)

    def test_forms_need_the_token(self):
        r = self.c.post('/projects', data={'url': 'example.com'})
        self.assertEqual(r.status_code, 400)

    def test_project_flow(self):
        r = self.c.post('/projects', data={'url': 'example.com', 'seconds': '20', 'csrf': self.csrf()}, follow_redirects=False)
        pid = int(r.headers['location'].rsplit('/', 1)[1])
        self.assertEqual(self.planned, [pid])
        p = db.one('SELECT * FROM projects WHERE id=?', pid)
        self.assertEqual((p['url'], p['seconds'], p['status']), ('https://example.com', 20, 'planning'))
        self.assertIn('Writing your script', self.c.get('/projects/%d' % pid).text)
        r = self.c.post('/projects', data={'url': 'http://127.0.0.1:9', 'csrf': self.csrf()}, follow_redirects=False)
        self.assertEqual(r.headers['location'], '/dashboard')
        # the planner finished: the editor shows the script and saving keeps edits
        db.run("UPDATE projects SET status='ready', name='Ledgerly', plan=? WHERE id=?", demo(), pid)
        html = self.c.get('/projects/%d' % pid).text
        self.assertIn('Ledgerly', html)
        plan = editor.load_plan(db.one('SELECT plan FROM projects WHERE id=?', pid)['plan'])
        form = {'csrf': self.csrf('/projects/%d' % pid), 'beat_count': str(len(plan['beats'])), 'action': 'save',
                'brand_name': 'Ledgerly Pro'}
        for i, b in enumerate(plan['beats']):
            form['beat-%d-template' % i] = b['template']
            form['beat-%d-say' % i] = b['say']
        self.c.post('/projects/%d/save' % pid, data=form)
        self.assertEqual(json.loads(db.one('SELECT plan FROM projects WHERE id=?', pid)['plan'])['brand']['name'], 'Ledgerly Pro')
        # render queues one job, and only one at a time
        form['action'] = 'render'
        self.c.post('/projects/%d/save' % pid, data=form)
        self.c.post('/projects/%d/render' % pid, data={'csrf': form['csrf']})
        self.assertEqual(db.one('SELECT COUNT(*) n FROM jobs WHERE project_id=?', pid)['n'], 1)
        jid = db.one('SELECT id FROM jobs WHERE project_id=?', pid)['id']
        self.assertEqual(self.c.get('/jobs/%d.json' % jid).json()['status'], 'queued')
        self.assertEqual(self.c.get('/jobs/%d/video' % jid).status_code, 404)
        r = self.c.post('/projects/%d/delete' % pid, data={'csrf': form['csrf']}, follow_redirects=False)
        self.assertIsNotNone(db.one('SELECT id FROM projects WHERE id=?', pid))   # still rendering
        db.run("UPDATE jobs SET status='done' WHERE id=?", jid)
        self.c.post('/projects/%d/delete' % pid, data={'csrf': form['csrf']})
        self.assertIsNone(db.one('SELECT id FROM projects WHERE id=?', pid))
        self.assertEqual(self.c.get('/projects/%d' % pid).status_code, 404)

    def test_previews_render(self):
        pid = db.run("INSERT INTO projects (url, name, status, plan, created, updated) VALUES (?,?,?,?,?,?)",
                     'https://ledgerly.test', 'Ledgerly', 'ready', demo(), db.now(), db.now()).lastrowid
        for path in ('/projects/%d/preview/0.png' % pid, '/projects/%d/cover.png' % pid, '/projects/%d/look/bold.jpg' % pid):
            r = self.c.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertGreater(len(r.content), 1000)


class FakeHTTP:
    """Stands in for urllib.request.urlopen and records each request."""
    def __init__(self, reply):
        self.reply, self.seen = reply, []

    def __call__(self, req, timeout=None):
        self.seen.append(req)
        body = self.reply(req) if callable(self.reply) else self.reply
        return io.BytesIO(body if isinstance(body, bytes) else json.dumps(body).encode())

    @property
    def last(self):
        r = self.seen[-1]
        return r.full_url, {k.lower(): v for k, v in r.header_items()}, r.data


PLAN = json.loads(demo())


class ScriptWriters(unittest.TestCase):
    def test_auto_order_and_choice(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            self.assertIsNone(llm.provider())
        with mock.patch.dict(os.environ, {'GEMINI_API_KEY': 'x', 'DEEPSEEK_API_KEY': 'y'}):
            self.assertEqual(llm.provider(), 'gemini')
            self.assertEqual(llm.describe(), ('Google Gemini', 'gemini-2.5-flash'))
        with mock.patch.dict(os.environ, {'GEMINI_API_KEY': 'x', 'LLM_PROVIDER': 'deepseek'}):
            self.assertIsNone(llm.provider())          # chosen, but its key is missing
        with mock.patch.dict(os.environ, {'LLM_PROVIDER': 'ollama', 'LLM_MODEL': 'qwen3'}):
            self.assertEqual(llm.describe(), ('Ollama (local)', 'qwen3'))
        with mock.patch.dict(os.environ, {'OPENAI_API_KEY': 'x', 'LLM_PROVIDER': 'none'}):
            self.assertIsNone(llm.provider())

    def test_openai_style_requests(self):
        reply = {'choices': [{'finish_reason': 'stop', 'message': {'content': '```json\n' + json.dumps(PLAN) + '\n```'}}],
                 'usage': {'prompt_tokens': 10, 'completion_tokens': 20}}
        cases = {'openai': ('OPENAI_API_KEY', 'https://api.openai.com/v1/chat/completions', 'json_schema'),
                 'gemini': ('GEMINI_API_KEY', 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions', 'json_schema'),
                 'mistral': ('MISTRAL_API_KEY', 'https://api.mistral.ai/v1/chat/completions', 'json_object'),
                 'groq': ('GROQ_API_KEY', 'https://api.groq.com/openai/v1/chat/completions', 'json_object'),
                 'deepseek': ('DEEPSEEK_API_KEY', 'https://api.deepseek.com/v1/chat/completions', 'json_object'),
                 'openrouter': ('OPENROUTER_API_KEY', 'https://openrouter.ai/api/v1/chat/completions', 'json_object')}
        for name, (var, url, fmt) in cases.items():
            http = FakeHTTP(reply)
            with mock.patch.dict(os.environ, {var: 'key-' + name}), mock.patch('urllib.request.urlopen', http):
                data, usage, used = llm.complete_json('system', 'user', planner.PLAN_SCHEMA)
            got_url, headers, body = http.last
            body = json.loads(body)
            self.assertEqual((used, got_url, headers['authorization']), (name, url, 'Bearer key-' + name))
            self.assertEqual(body['model'], llm.PROVIDERS[name][3])
            self.assertEqual(body['response_format']['type'], fmt)
            self.assertEqual(fmt == 'json_object', 'JSON schema' in body['messages'][0]['content'], name)
            self.assertEqual((data['beats'][0]['template'], usage['output_tokens']), (PLAN['beats'][0]['template'], 20))

    def test_local_ollama_has_no_key(self):
        http = FakeHTTP({'choices': [{'message': {'content': 'Here you go: ' + json.dumps(PLAN)}}]})
        with mock.patch.dict(os.environ, {'LLM_PROVIDER': 'ollama'}), mock.patch('urllib.request.urlopen', http):
            llm.complete_json('s', 'u', planner.PLAN_SCHEMA)
        url, headers, _ = http.last
        self.assertEqual(url, 'http://localhost:11434/v1/chat/completions')
        self.assertNotIn('authorization', headers)

    def test_planner_uses_provider_and_falls_back(self):
        site = {'name': 'Ledgerly', 'url': 'https://ledgerly.test', 'host': 'ledgerly.test', 'title': 'Ledgerly', 'description': 'Books.',
                'headings': ['Bookkeeping'], 'buttons': ['Start'], 'texts': ['a', 'b'], 'colors': {}, 'logo': None}
        reply = {'choices': [{'message': {'content': json.dumps(PLAN)}}]}
        with mock.patch.dict(os.environ, {'MISTRAL_API_KEY': 'm'}), mock.patch('urllib.request.urlopen', FakeHTTP(reply)), \
                mock.patch.object(planner, 'as_prompt_text', lambda s: 'site text'):
            self.assertEqual(planner.build_plan(site)['planner'], 'mistral')

        def boom(req):
            raise OSError('down')
        with mock.patch.dict(os.environ, {'MISTRAL_API_KEY': 'm'}), mock.patch('urllib.request.urlopen', FakeHTTP(boom)), \
                mock.patch.object(planner, 'as_prompt_text', lambda s: 'site text'), mock.patch.object(planner, 'plan_heuristic',
                                                                                                     lambda *a: (PLAN, {})):
            self.assertEqual(planner.build_plan(site)['planner'], 'draft')


def wav(pcm):
    return b'RIFF' + struct.pack('<I', 36 + len(pcm)) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, 1, 24000, 48000, 2, 16) + \
        b'data' + struct.pack('<I', len(pcm)) + pcm


class Voices(unittest.TestCase):
    PCM = struct.pack('<4h', 1, 2, 3, 4)

    def test_auto_order_and_choice(self):
        self.assertIsNone(tts.provider())
        with mock.patch.dict(os.environ, {'DEEPGRAM_API_KEY': 'd', 'OPENAI_API_KEY': 'o'}):
            self.assertEqual(tts.provider(), 'openai')
            self.assertEqual(tts.describe(), ('OpenAI', 'alloy'))
        with mock.patch.dict(os.environ, {'AZURE_SPEECH_KEY': 'a'}):
            self.assertIsNone(tts.provider())           # Azure needs the region too
        with mock.patch.dict(os.environ, {'OPENAI_API_KEY': 'o', 'TTS_PROVIDER': 'local'}):
            self.assertIsNone(tts.provider())

    def test_requests_and_audio(self):
        cases = {
            'openai': ({'OPENAI_API_KEY': 'o', 'OPENAI_VOICE': 'nova'}, PCM_REPLY,
                       'https://api.openai.com/v1/audio/speech', 'authorization', 'Bearer o'),
            'google': ({'GOOGLE_TTS_API_KEY': 'g'}, {'audioContent': base64.b64encode(wav(PCM_BYTES)).decode()},
                       'https://texttospeech.googleapis.com/v1/text:synthesize', 'x-goog-api-key', 'g'),
            'azure': ({'AZURE_SPEECH_KEY': 'a', 'AZURE_SPEECH_REGION': 'westeurope'}, PCM_REPLY,
                      'https://westeurope.tts.speech.microsoft.com/cognitiveservices/v1', 'ocp-apim-subscription-key', 'a'),
            'deepgram': ({'DEEPGRAM_API_KEY': 'd'}, PCM_REPLY,
                         'https://api.deepgram.com/v1/speak?model=aura-2-thalia-en&encoding=linear16&sample_rate=24000&container=none',
                         'authorization', 'Token d'),
        }
        for name, (env, reply, url, hname, hval) in cases.items():
            http = FakeHTTP(reply)
            text = 'Hello from %s & <friends>.' % name
            with mock.patch.dict(os.environ, env), mock.patch('urllib.request.urlopen', http):
                pcm, billed = tts.line(text)
                again, billed2 = tts.line(text)           # cached: no second request
            got_url, headers, body = http.last
            self.assertEqual((got_url, headers[hname], len(http.seen)), (url, hval, 1), name)
            self.assertEqual((list(pcm), billed, billed2), ([1, 2, 3, 4], len(text), 0), name)
            if name == 'azure':
                self.assertIn(b'&amp; &lt;friends&gt;', body)
            if name == 'openai':
                self.assertEqual(json.loads(body)['voice'], 'nova')

    def test_bad_azure_region_is_refused(self):
        with mock.patch.dict(os.environ, {'AZURE_SPEECH_KEY': 'a', 'AZURE_SPEECH_REGION': 'evil.com/x?'}), \
                mock.patch('urllib.request.urlopen', FakeHTTP(b'')):
            with self.assertRaises(RuntimeError):
                tts.line('hi there')


PCM_BYTES = Voices.PCM
PCM_REPLY = Voices.PCM
