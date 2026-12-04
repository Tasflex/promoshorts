"""Run: .venv/bin/python -m unittest discover tests"""
import json
import os
import re
import tempfile
import unittest

os.environ['DATA_DIR'] = tempfile.mkdtemp()
os.environ.pop('ANTHROPIC_API_KEY', None)
os.environ.pop('ELEVENLABS_API_KEY', None)

from fastapi.testclient import TestClient  # noqa: E402

from pipeline import editor  # noqa: E402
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
        self.assertIn('ANTHROPIC_API_KEY', html)
        self.assertIn('ELEVENLABS_API_KEY', html)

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
