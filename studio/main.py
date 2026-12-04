"""PromoShorts studio: paste a website, edit the script, render a vertical promo video. One person, no login.

Run: uvicorn studio.main:app   (then open http://localhost:8000)
"""
import hmac
import json
import os
import re
import secrets
import shutil
from concurrent.futures import ThreadPoolExecutor

from . import config   # loads .env before the engine reads its settings

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import ChoiceLoader, FileSystemLoader
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

import engine
from engine.looks import LOOK_DOCS, LOOKS
from engine.templates import TEMPLATE_DOCS, TEMPLATE_FIELDS, TEMPLATE_LABELS, TEMPLATES
from engine import tts
from engine.tts import VOICE_NAMES, VOICES, sample as voice_sample
from pipeline import editor, llm
from pipeline.planner import estimated_seconds
from pipeline.scrape import UnsafeURL, check_url

from . import db, settings, worker

settings.apply()   # keys saved on the Settings page override .env

MAX_SECONDS = 185

app = FastAPI(title=config.APP_NAME + ' studio')
app.add_middleware(SessionMiddleware, secret_key=config.SECRET_KEY, same_site='strict', max_age=60 * 60 * 24 * 30)
# no login: refuse requests addressed to any other host name (stops DNS-rebinding pages from driving the studio)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)


def _first_dir(*paths):
    return next((p for p in paths if os.path.isdir(p)), paths[0])


# In the PromoShorts repo the editor template and styles live with the hosted app; the export copies them here.
STATIC = _first_dir(os.path.join(config.HERE, 'static'), os.path.join(config.ROOT, '..', 'app', 'static'))
app.mount('/static', StaticFiles(directory=STATIC), name='static')
tpl = Jinja2Templates(directory=os.path.join(config.HERE, 'templates'))
tpl.env.loader = ChoiceLoader([FileSystemLoader(os.path.join(config.HERE, 'templates')),
                               FileSystemLoader(os.path.join(config.ROOT, '..', 'app', 'templates'))])


@app.on_event('startup')
def startup():
    db.init()
    worker.start()


def csrf_token(request):
    t = request.session.get('csrf')
    if not t:
        t = request.session['csrf'] = secrets.token_urlsafe(24)
    return t


def check_csrf(request, token):
    if not token or not hmac.compare_digest(token, request.session.get('csrf', '')):
        raise HTTPException(400, 'Form expired, go back and try again.')


def page(request, name, **ctx):
    ctx.update(request=request, app_name=config.APP_NAME, csrf=csrf_token(request), repo_url=config.REPO_URL,
               hosted_url=config.HOSTED_URL, billing=False, cost=0,
               flash=request.session.pop('flash', None), path=request.url.path,
               css_ver=int(os.path.getmtime(os.path.join(STATIC, 'style.css'))))
    return tpl.TemplateResponse(request, name, ctx)


def engines():
    """What writes the scripts and what speaks them, from the keys in .env. A bad setting is shown, not raised."""
    out = {'writer': None, 'voice': None, 'problems': []}
    for k, mod in (('writer', llm), ('voice', tts)):
        try:
            out[k] = mod.describe()
        except ValueError as e:
            out['problems'].append(str(e))
    out['writers'] = [v[0] for v in llm.PROVIDERS.values()]
    out['voices'] = [v[0] for v in tts.PROVIDERS.values()]
    return out


def eleven_voices():
    try:
        return VOICES if tts.provider() == 'elevenlabs' else []
    except ValueError:
        return []


def go(url, flash=None, request=None):
    if flash and request is not None:
        request.session['flash'] = flash
    return RedirectResponse(url, status_code=303)


def get_project(pid):
    p = db.one('SELECT * FROM projects WHERE id=?', pid)
    if not p:
        raise HTTPException(404)
    return p


# ---------------------------------------------------------------- projects

VOICE_FIELDS = {   # voice service -> its settings: (variable, label, 'key' | 'voice' | 'model' | 'text')
    'elevenlabs': [('ELEVENLABS_API_KEY', 'API key', 'key'), ('ELEVEN_MODEL', 'Model', 'model')],
    'openai': [('OPENAI_VOICE', 'Voice', 'voice'), ('OPENAI_TTS_MODEL', 'Model', 'model'),
               ('OPENAI_TTS_INSTRUCTIONS', 'Speaking style (optional)', 'text')],
    'google': [('GOOGLE_TTS_API_KEY', 'API key', 'key'), ('GOOGLE_VOICE', 'Voice', 'voice')],
    'azure': [('AZURE_SPEECH_KEY', 'API key', 'key'), ('AZURE_SPEECH_REGION', 'Region (e.g. eastus)', 'text'),
              ('AZURE_VOICE', 'Voice', 'voice')],
    'deepgram': [('DEEPGRAM_API_KEY', 'API key', 'key'), ('DEEPGRAM_VOICE', 'Voice', 'voice')],
}


PLACEHOLDERS = {'ELEVEN_MODEL': tts.MODEL, 'OPENAI_TTS_MODEL': 'the newest from your list', 'AZURE_SPEECH_REGION': 'eastus',
                'OPENAI_TTS_INSTRUCTIONS': 'e.g. Upbeat, friendly product narrator', 'GOOGLE_VOICE': 'a Chirp 3 HD voice from the list'}


def settings_view():
    saved = settings.load()
    want_llm = (os.environ.get('LLM_PROVIDER') or 'auto').lower()
    live_llm = [p for p in llm.PROVIDERS if (p != 'ollama' and llm.has_key(p)) or (p == 'ollama' and want_llm == 'ollama')]
    live_tts = [p for p in tts.PROVIDERS if tts.has_key(p)]
    with ThreadPoolExecutor(8) as pool:   # ask the providers for their lists at the same time
        models = dict(zip(live_llm, pool.map(llm.list_models, live_llm)))
        voices = dict(zip(live_tts, pool.map(tts.options, live_tts)))
    writers = []
    for p, (label, key_var, _base, fixed, _mode) in llm.PROVIDERS.items():
        ids, err = models.get(p, ([], ''))
        writers.append(dict(name=p, label=label, key_var=key_var, key_set=bool(key_var and os.environ.get(key_var)),
                            key_mask=settings.masked(key_var) if key_var else '', key_src=settings.source(key_var, saved) if key_var else '',
                            model_var=llm.model_var(p), model=os.environ.get(llm.model_var(p), ''), live=p in models,
                            models=llm.rank(ids) if ids else [], error=err,
                            auto=fixed or (llm.rank(ids)[0] if ids else '')))
    services = []
    for p, (label, _vars, _vv, _default) in tts.PROVIDERS.items():
        opt = voices.get(p, {'voices': [], 'models': [], 'error': ''})
        fields = [dict(var=v, label=l, kind=k, value='' if k == 'key' else os.environ.get(v, ''), set=bool(os.environ.get(v)),
                       mask=settings.masked(v) if k == 'key' else '', src=settings.source(v, saved),
                       options=opt['voices'] if k == 'voice' else opt['models'] if k == 'model' else [],
                       hint=PLACEHOLDERS.get(v) or (tts.PROVIDERS[p][3] if k == 'voice' else '') or 'the best from the live list')
                  for v, l, k in VOICE_FIELDS[p]]
        services.append(dict(name=p, label=label, ready=tts.has_key(p), fields=fields, error=opt['error'],
                             note='Uses the OpenAI key from the script writer list.' if p == 'openai' else
                             'Pick the voice in each project\'s editor.' if p == 'elevenlabs' else ''))
    return dict(writers=writers, services=services, eng=engines(), llm_choice=want_llm,
                tts_choice=(os.environ.get('TTS_PROVIDER') or 'auto').lower(), language=os.environ.get('TTS_LANGUAGE', ''),
                settings_path=settings.PATH)


@app.get('/settings', response_class=HTMLResponse)
def settings_page(request: Request):
    return page(request, 'settings.html', **settings_view())


@app.post('/settings')
async def settings_save(request: Request):
    form = await request.form()
    check_csrf(request, form.get('csrf', ''))
    problems = settings.update(dict(form))
    return go('/settings', ' '.join(problems) if problems else 'Saved. New projects use these settings.', request)


@app.get('/')
def home():
    return RedirectResponse('/dashboard', status_code=303)


@app.get('/dashboard', response_class=HTMLResponse)
def dashboard(request: Request):
    projects = db.all_('SELECT p.*, (SELECT COUNT(*) FROM jobs j WHERE j.project_id=p.id AND j.status=\'done\') videos '
                       'FROM projects p ORDER BY p.id DESC')
    return page(request, 'dashboard.html', projects=projects, eng=engines())


@app.post('/projects')
async def new_project(request: Request):
    form = await request.form()
    check_csrf(request, form.get('csrf', ''))
    url = (form.get('url') or '').strip()[:500]
    if not url:
        return go('/dashboard', 'Paste a website address first.', request)
    if not re.match(r'^https?://', url):
        url = 'https://' + url
    try:
        check_url(url)
    except UnsafeURL as e:
        return go('/dashboard', str(e), request)
    seconds = int(form.get('seconds') or 40) if str(form.get('seconds') or '40').isdigit() else 40
    seconds = seconds if seconds in (20, 40, 60) else 40
    t = db.now()
    pid = db.run("INSERT INTO projects (url, seconds, audience, status, created, updated) VALUES (?,?,?,?,?,?)",
                 url, seconds, (form.get('audience') or '').strip()[:200], 'planning', t, t).lastrowid
    worker.plan_project(pid)
    return go('/projects/%d' % pid)


@app.get('/projects/{pid}', response_class=HTMLResponse)
def project(request: Request, pid: int):
    p = get_project(pid)
    plan = editor.load_plan(p['plan'])
    jobs = db.all_('SELECT id, status, progress, error, seconds, created FROM jobs WHERE project_id=? ORDER BY id DESC', pid)
    return page(request, 'project.html', p=p, plan=plan, jobs=jobs, ver=editor.plan_version(p['plan']),
                templates=list(TEMPLATES), docs=TEMPLATE_DOCS, labels=TEMPLATE_LABELS, fields=TEMPLATE_FIELDS, looks=LOOKS,
                look_docs=LOOK_DOCS, look_ver=editor.look_version(plan) if plan else '',
                voices=eleven_voices(), est=estimated_seconds(plan) if plan else 0)


@app.get('/projects/{pid}/status')
def project_status(pid: int):
    p = get_project(pid)
    return {'status': p['status'], 'error': p['error']}


@app.post('/projects/{pid}/retry')
async def retry_plan(request: Request, pid: int):
    form = await request.form()
    check_csrf(request, form.get('csrf', ''))
    get_project(pid)
    db.run("UPDATE projects SET status='planning', error=NULL WHERE id=?", pid)
    worker.plan_project(pid)
    return go('/projects/%d' % pid)


@app.post('/projects/{pid}/delete')
async def delete_project(request: Request, pid: int):
    form = await request.form()
    check_csrf(request, form.get('csrf', ''))
    get_project(pid)
    if db.one("SELECT id FROM jobs WHERE project_id=? AND status IN ('queued','running')", pid):
        return go('/dashboard', 'A video is still rendering for that project. Try again when it is done.', request)
    db.run('DELETE FROM jobs WHERE project_id=?', pid)
    db.run('DELETE FROM projects WHERE id=?', pid)
    shutil.rmtree(os.path.join(config.DATA, 'projects', str(pid)), ignore_errors=True)
    return go('/dashboard', 'Project deleted.', request)


@app.post('/projects/{pid}/save')
async def save(request: Request, pid: int):
    form = await request.form()
    check_csrf(request, form.get('csrf', ''))
    p = get_project(pid)
    plan = editor.load_plan(p['plan'])
    if not plan:
        raise HTTPException(400, 'Project is not ready yet')
    plan = editor.plan_from_form(form, plan)
    action = form.get('action') or 'save'
    anchor = editor.apply_action(plan, action, form.get('new_template'))
    db.run('UPDATE projects SET plan=?, updated=? WHERE id=?', json.dumps(plan), db.now(), pid)
    if action == 'render':
        return render_project(request, pid)
    return go('/projects/%d%s' % (pid, anchor), 'Saved.' if action == 'save' else None, request)


@app.post('/projects/{pid}/render')
async def render_route(request: Request, pid: int):
    form = await request.form()
    check_csrf(request, form.get('csrf', ''))
    return render_project(request, pid)


def render_project(request, pid):
    p = get_project(pid)
    plan = editor.load_plan(p['plan'])
    if not plan or not plan['beats']:
        return go('/projects/%d' % pid, 'Nothing to render yet.', request)
    if estimated_seconds(plan) > MAX_SECONDS:
        return go('/projects/%d' % pid, 'That script is over 3 minutes. Shorten it to stay a Short.', request)
    if db.one("SELECT id FROM jobs WHERE project_id=? AND status IN ('queued','running')", pid):
        return go('/projects/%d' % pid, 'A render is already in progress for this project.', request)
    db.run("INSERT INTO jobs (project_id, status, plan, created) VALUES (?,?,?,?)", pid, 'queued', json.dumps(plan), db.now())
    worker.enqueue()
    return go('/projects/%d#renders' % pid, 'Rendering started.', request)


# ---------------------------------------------------------------- previews

def _cached(pid, name, draw):
    d = os.path.join(worker.project_dir(pid), 'previews')
    os.makedirs(d, exist_ok=True)
    out = os.path.join(d, name)
    if not os.path.exists(out):
        draw(out)
    return FileResponse(out, headers={'Cache-Control': 'private, max-age=86400'})


@app.get('/projects/{pid}/preview/{i}.png')
def preview(pid: int, i: int, v: str = ''):
    p = get_project(pid)
    plan = editor.load_plan(p['plan'])
    if not plan or not (0 <= i < len(plan['beats'])):
        raise HTTPException(404)
    return _cached(pid, '%s_%d.png' % (editor.plan_version(p['plan']), i), lambda out: engine.render_still(plan, i, out))


@app.get('/projects/{pid}/cover.png')
def cover_preview(pid: int, v: str = ''):
    p = get_project(pid)
    plan = editor.load_plan(p['plan'])
    if not plan:
        raise HTTPException(404)
    return _cached(pid, '%s_cover.png' % editor.plan_version(p['plan']), lambda out: engine.render_cover(plan, out))


@app.get('/projects/{pid}/look/{name}.jpg')
def look_thumb(pid: int, name: str, v: str = ''):
    p = get_project(pid)
    plan = editor.load_plan(p['plan'])
    if not plan or name not in LOOKS:
        raise HTTPException(404)

    def draw(out):
        if plan.get('beats'):
            engine.render_still(dict(plan, look=name), 0, out, at=0.9, thumb=(360, 640))
        else:
            engine.render_cover(dict(plan, look=name), out, thumb=(360, 640))
    return _cached(pid, 'look_%s_%s.jpg' % (editor.look_version(plan), name), draw)


@app.get('/voices/{name}.mp3')
def voice_preview(name: str):
    if name not in VOICE_NAMES:
        raise HTTPException(404)
    try:
        path = voice_sample(name)
    except Exception:
        path = None
    if not path:
        raise HTTPException(404)
    return FileResponse(path, media_type='audio/mpeg', headers={'Cache-Control': 'private, max-age=604800'})


# ---------------------------------------------------------------- finished videos

def get_job(jid):
    j = db.one('SELECT * FROM jobs WHERE id=?', jid)
    if not j:
        raise HTTPException(404)
    return j


@app.get('/jobs/{jid}.json')
def job_status(jid: int):
    j = get_job(jid)
    return JSONResponse({'status': j['status'], 'progress': j['progress'], 'error': j['error'], 'seconds': j['seconds']})


@app.get('/jobs/{jid}/video')
def job_video(jid: int, download: int = 0):
    j = get_job(jid)
    if j['status'] != 'done' or not j['video'] or not os.path.exists(j['video']):
        raise HTTPException(404)
    return FileResponse(j['video'], media_type='video/mp4', filename=('promo_%d.mp4' % jid) if download else None)


@app.get('/jobs/{jid}/cover')
def job_cover(jid: int, download: int = 0):
    j = get_job(jid)
    if not j['cover'] or not os.path.exists(j['cover']):
        raise HTTPException(404)
    return FileResponse(j['cover'], media_type='image/png', filename=('cover_%d.png' % jid) if download else None)
