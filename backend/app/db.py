import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DATA = Path(os.environ.get('DATA_DIR', './data')).resolve()
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / 'catbutler.sqlite3'


@contextmanager
def connect():
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    try:
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()


def init():
    with connect() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS cats(id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id),
          number INTEGER NOT NULL, name TEXT NOT NULL, birthday TEXT, sex TEXT NOT NULL DEFAULT 'unknown',
          neutered INTEGER NOT NULL DEFAULT 0, weight_kg REAL, notes TEXT NOT NULL DEFAULT '',
          active INTEGER NOT NULL DEFAULT 1, demo INTEGER NOT NULL DEFAULT 0, UNIQUE(owner,number));
        CREATE TABLE IF NOT EXISTS photos(id TEXT PRIMARY KEY, cat_id INTEGER NOT NULL REFERENCES cats(id),
          path TEXT NOT NULL, embedding TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id),
          name TEXT NOT NULL, token_hash TEXT NOT NULL, last_seen TEXT, status TEXT NOT NULL DEFAULT '{}');
        CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, device_id TEXT NOT NULL REFERENCES devices(id),
          cat_id INTEGER REFERENCES cats(id), kind TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT NOT NULL,
          day TEXT NOT NULL, duration_s REAL, clump_g REAL, source TEXT NOT NULL, confidence REAL, quality TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS events_cat_day ON events(cat_id,day);
        CREATE TABLE IF NOT EXISTS coverage(device_id TEXT NOT NULL REFERENCES devices(id), day TEXT NOT NULL,
          seconds INTEGER NOT NULL, max_gap_s INTEGER NOT NULL, source TEXT NOT NULL,
          PRIMARY KEY(device_id,day,source));
        CREATE TABLE IF NOT EXISTS commands(id TEXT PRIMARY KEY, device_id TEXT NOT NULL REFERENCES devices(id),
          action TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
          result TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS assessments(cat_id INTEGER NOT NULL REFERENCES cats(id), day TEXT NOT NULL,
          source TEXT NOT NULL, payload TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(cat_id,day,source));
        CREATE TABLE IF NOT EXISTS acknowledgements(owner INTEGER NOT NULL REFERENCES users(id), alert_key TEXT NOT NULL,
          created_at TEXT NOT NULL, PRIMARY KEY(owner,alert_key));
        ''')

