import sqlite3
import threading
import time

from . import config

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  id INTEGER PRIMARY KEY, url TEXT NOT NULL, name TEXT, seconds INTEGER NOT NULL DEFAULT 40, audience TEXT DEFAULT '',
  status TEXT NOT NULL, error TEXT, plan TEXT, created REAL NOT NULL, updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  status TEXT NOT NULL, progress REAL NOT NULL DEFAULT 0, error TEXT, plan TEXT NOT NULL, video TEXT, cover TEXT,
  seconds REAL, tts_chars INTEGER DEFAULT 0, created REAL NOT NULL, finished REAL
);
"""


def conn():
    c = getattr(_local, 'c', None)
    if c is None:
        c = sqlite3.connect(config.DB_PATH, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA journal_mode=WAL')
        c.execute('PRAGMA foreign_keys=ON')
        _local.c = c
    return c


def init():
    conn().executescript(SCHEMA)
    # work that was running when the studio stopped: renders go back in the queue, script writing is retried by hand
    conn().execute("UPDATE jobs SET status='queued', progress=0 WHERE status='running'")
    conn().execute("UPDATE projects SET status='error', error='Interrupted, try again' WHERE status='planning'")


def one(sql, *a):
    return conn().execute(sql, a).fetchone()


def all_(sql, *a):
    return conn().execute(sql, a).fetchall()


def run(sql, *a):
    return conn().execute(sql, a)


def now():
    return time.time()
