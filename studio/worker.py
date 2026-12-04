"""Background work: reading a site and writing its script, and rendering videos one at a time."""
import json
import os
import threading
import time
import traceback

import engine
from pipeline.planner import build_plan
from pipeline.site import read_site

from . import config, db

_wake = threading.Event()


def project_dir(pid):
    d = os.path.join(config.DATA, 'projects', str(pid))
    os.makedirs(d, exist_ok=True)
    return d


def plan_project(pid):
    def go():
        p = db.one('SELECT * FROM projects WHERE id=?', pid)
        try:
            site = read_site(p['url'], project_dir(pid))
            plan = build_plan(site, p['seconds'], p['audience'] or '')
            with open(os.path.join(project_dir(pid), 'site.json'), 'w') as f:
                json.dump(site, f)
            db.run("UPDATE projects SET status='ready', name=?, plan=?, error=NULL, updated=? WHERE id=?",
                   site['name'], json.dumps(plan), db.now(), pid)
        except Exception as e:
            traceback.print_exc()
            db.run("UPDATE projects SET status='error', error=?, updated=? WHERE id=?", str(e)[:300], db.now(), pid)
    threading.Thread(target=go, daemon=True).start()


def enqueue():
    _wake.set()


def _run_job(job):
    jid = job['id']
    plan = json.loads(job['plan'])
    out_dir = os.path.join(project_dir(job['project_id']), 'renders')
    os.makedirs(out_dir, exist_ok=True)
    video = os.path.join(out_dir, 'job%d.mp4' % jid)
    cover = os.path.join(out_dir, 'job%d_cover.png' % jid)
    last = [0.0]

    def progress(p):
        if p - last[0] >= 0.03:
            last[0] = p
            db.run('UPDATE jobs SET progress=? WHERE id=?', round(p, 3), jid)

    try:
        engine.render_cover(plan, cover)
        seconds, chars = engine.render_video(plan, video, progress=progress)
        db.run("UPDATE jobs SET status='done', progress=1, video=?, cover=?, seconds=?, tts_chars=?, finished=? WHERE id=?",
               video, cover, seconds, chars, db.now(), jid)
    except Exception as e:
        traceback.print_exc()
        db.run("UPDATE jobs SET status='failed', error=?, finished=? WHERE id=?", str(e)[:300], db.now(), jid)


def _loop():
    while True:
        job = db.one("SELECT * FROM jobs WHERE status='queued' ORDER BY id LIMIT 1")
        if not job:
            _wake.wait(5)
            _wake.clear()
            continue
        if db.run("UPDATE jobs SET status='running' WHERE id=? AND status='queued'", job['id']).rowcount == 1:
            _run_job(job)
        time.sleep(0.1)


def start():
    threading.Thread(target=_loop, daemon=True, name='render-worker').start()
