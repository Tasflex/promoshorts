"""Settings for the local studio. Everything comes from .env next to the project (see .env.example)."""
import os
import re
import secrets

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _load_env():
    p = os.path.join(ROOT, '.env')
    if os.path.exists(p):
        for ln in open(p, encoding='utf-8'):
            ln = ln.strip()
            if ln and not ln.startswith('#') and '=' in ln:
                k, v = ln.split('=', 1)
                v = re.split(r'\s+#', v, maxsplit=1)[0]   # allow trailing "  # comment"
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()

APP_NAME = os.environ.get('APP_NAME', 'PromoShorts')
DATA = os.environ.get('DATA_DIR', os.path.join(ROOT, 'data'))
DB_PATH = os.path.join(DATA, 'studio.db')
REPO_URL = os.environ.get('REPO_URL', 'https://github.com/Tasflex/promoshorts')
HOSTED_URL = os.environ.get('HOSTED_URL', 'https://promoshortsz.com')
# The studio has no login, so it only answers to these host names. Add yours (comma-separated) to reach it
# from another machine, and only on a network you trust.
ALLOWED_HOSTS = [h.strip() for h in os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',') if h.strip()]

os.makedirs(DATA, exist_ok=True)


def _secret():
    """A random key kept in the data folder, used to sign the session cookie that holds the form token."""
    p = os.path.join(DATA, 'secret.key')
    if not os.path.exists(p):
        with open(p, 'w') as f:
            f.write(secrets.token_urlsafe(32))
    return open(p).read().strip()


SECRET_KEY = os.environ.get('SECRET_KEY') or _secret()
ELEVENLABS = bool(os.environ.get('ELEVENLABS_API_KEY'))
ANTHROPIC = bool(os.environ.get('ANTHROPIC_API_KEY') or os.environ.get('ANTHROPIC_AUTH_TOKEN'))
