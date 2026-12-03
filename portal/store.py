import contextlib
import hashlib
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path
from werkzeug.security import generate_password_hash, check_password_hash

ROLES = {'Super Admin', 'Admin', 'User'}

def connect(path):
    c = sqlite3.connect(path, timeout=10, uri=str(path).startswith("file:"))
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    c.execute('PRAGMA busy_timeout=10000')
    return c

@contextlib.contextmanager
def database(path):
    c = connect(path)
    try:
        with c:
            yield c
    finally:
        c.close()

def init(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with database(path) as c:
        c.executescript('''
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
 password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('Super Admin','Admin','User')),
 active INTEGER NOT NULL DEFAULT 1, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 csrf TEXT NOT NULL, created_at REAL NOT NULL, last_seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, actor INTEGER, action TEXT NOT NULL,
 target TEXT NOT NULL, detail TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS login_attempts(id INTEGER PRIMARY KEY, ip TEXT NOT NULL, username TEXT NOT NULL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS login_window ON login_attempts(created_at,ip,username);
CREATE TABLE IF NOT EXISTS drafts(id INTEGER PRIMARY KEY, title TEXT NOT NULL, version TEXT NOT NULL,
 category TEXT NOT NULL, url TEXT NOT NULL, content TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
 author INTEGER NOT NULL REFERENCES users(id), created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, outcome TEXT NOT NULL,
 duration_ms INTEGER, guide_id INTEGER, confidence TEXT, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS activity_time ON activity(created_at);
CREATE TABLE IF NOT EXISTS heartbeat(id INTEGER PRIMARY KEY CHECK(id=1), updated_at REAL NOT NULL);
''')
    with database(path) as c:
        if 'base_hash' not in {r[1] for r in c.execute('PRAGMA table_info(drafts)')}:
            c.execute("ALTER TABLE drafts ADD COLUMN base_hash TEXT NOT NULL DEFAULT ''")
    with database(path) as c:
        if 'metadata_json' not in {r[1] for r in c.execute('PRAGMA table_info(drafts)')}:
            c.execute("ALTER TABLE drafts ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'")
    os.chmod(path, 0o600)

def audit(c, actor, action, target='', detail=''):
    c.execute('INSERT INTO audit(actor,action,target,detail,created_at) VALUES(?,?,?,?,?)',
              (actor, action, str(target), str(detail)[:500], time.time()))

def password_hash(password):
    if len(password) < 14 or len(password) > 256:
        raise ValueError('Use a password of 14 to 256 characters.')
    return generate_password_hash(password, method='scrypt:32768:8:1')

def create_user(path, username, password, role, actor=None):
    import re
    if role not in ROLES or not re.fullmatch(r'[A-Za-z0-9_.@+-]{3,80}', username):
        raise ValueError('Invalid username or role.')
    hashed = password_hash(password)
    with database(path) as c:
        cur=c.execute('INSERT INTO users(username,password_hash,role,created_at) VALUES(?,?,?,?)',
                      (username.lower(), hashed, role, time.time()))
        audit(c, actor, 'user.create', cur.lastrowid, role)
        return cur.lastrowid

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def login(path, username, password, ip):
    now=time.time(); username=username.lower()[:80]
    with database(path) as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('DELETE FROM login_attempts WHERE created_at < ?', (now-900,))
        ip_count=c.execute('SELECT count(*) FROM login_attempts WHERE ip=?',(ip,)).fetchone()[0]
        name_count=c.execute('SELECT count(*) FROM login_attempts WHERE username=?',(username,)).fetchone()[0]
        if ip_count>=30 or name_count>=8:
            audit(c,None,'login.throttled',username)
            return None
        row=c.execute('SELECT * FROM users WHERE username=?',(username,)).fetchone()
        # Dummy hash check avoids an inexpensive unknown-user timing path.
        hashed=row['password_hash'] if row else DUMMY_HASH
        valid=check_password_hash(hashed,password[:256])
        if not row or not row['active'] or not valid:
            c.execute('INSERT INTO login_attempts(ip,username,created_at) VALUES(?,?,?)',(ip,username,now))
            audit(c,None,'login.failed',username)
            return None
        token=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32)
        c.execute('DELETE FROM sessions WHERE created_at < ? OR last_seen < ?', (now-28800,now-1800))
        c.execute('INSERT INTO sessions VALUES(?,?,?,?,?)',(digest(token),row['id'],csrf,now,now))
        audit(c,row['id'],'login.success')
        return token

DUMMY_HASH=generate_password_hash('unused-'+secrets.token_hex(16),method='scrypt:32768:8:1')

def session_user(path, token):
    now=time.time()
    with database(path) as c:
        row=c.execute('''SELECT u.*,s.csrf,s.created_at AS session_created,s.last_seen FROM sessions s
 JOIN users u ON u.id=s.user_id WHERE s.token_hash=?''',(digest(token),)).fetchone()
        if not row or not row['active'] or now-row['session_created']>28800 or now-row['last_seen']>1800:
            c.execute('DELETE FROM sessions WHERE token_hash=?',(digest(token),))
            return None
        c.execute('UPDATE sessions SET last_seen=? WHERE token_hash=?',(now,digest(token)))
        return dict(row)


def guide_hash(row):
    if not row: return ''
    return hashlib.sha256(json.dumps([row[k] or '' for k in ['title','version','category','url','content']],ensure_ascii=False).encode()).hexdigest()


def guide_metadata(row):
    if not row: return '{}'
    if 'metadata_json' in row.keys(): return row['metadata_json'] or '{}'
    data={k:row[k] for k in ['description','updated_at','links_json','headings_json','crawled_at'] if k in row.keys()}
    if 'id' in row.keys(): data['original_guide_id']=row['id']
    return json.dumps(data,ensure_ascii=False)
