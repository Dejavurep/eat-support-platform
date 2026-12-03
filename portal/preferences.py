"""User timezones and shared category names. All stored event times remain UTC."""
from collections import Counter, defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo, available_timezones
import unicodedata
from portal import store

ZONES=sorted(available_timezones())

def valid_zone(name):
    if name not in ZONES: raise ValueError('Choose a valid timezone.')
    return name

def format_time(value, zone='UTC'):
    try:
        return datetime.fromtimestamp(float(value), ZoneInfo(zone)).strftime('%Y-%m-%d %H:%M:%S %Z (%z)')
    except (TypeError, ValueError, OverflowError, OSError): return 'Unknown'

def local_day(value, zone):
    return datetime.fromtimestamp(value, ZoneInfo(zone)).strftime('%Y-%m-%d')

def daily_counts(rows, zone):
    totals=Counter(local_day(r['created_at'],zone) for r in rows)
    return [{'day':day,'requests':totals[day]} for day in sorted(totals,reverse=True)]

def usage_rows(rows,zone):
    totals={}
    for r in rows:
        key=(local_day(r['created_at'],zone),r['kind'],r['outcome'])
        a=totals.setdefault(key,[0,0,0]);a[0]+=1
        if r['duration_ms'] is not None: a[1]+=r['duration_ms'];a[2]+=1
    return [(*key,v[0],round(v[1]/v[2]) if v[2] else '',zone) for key,v in sorted(totals.items())]

def category_key(name):
    return unicodedata.normalize('NFKC',name).casefold()

def clean_category(name):
    value=' '.join(name.split())
    if len(value)>150: raise ValueError('Category must be at most 150 characters.')
    if any(ord(c)<32 for c in value): raise ValueError('Invalid category.')
    return value

def init(path,knowledge_path):
    with store.database(path) as c:
        c.executescript("""
CREATE TABLE IF NOT EXISTS user_preferences(user_id INTEGER PRIMARY KEY REFERENCES users(id),
 timezone TEXT NOT NULL DEFAULT 'UTC', dismissed_zone TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS categories(name_key TEXT PRIMARY KEY, name TEXT NOT NULL);
""")
        names=[r[0] for r in c.execute('SELECT DISTINCT category FROM drafts ORDER BY id')]
        with store.database('file:'+str(knowledge_path)+'?mode=ro') as kb:
            names=[r[0] for r in kb.execute('SELECT DISTINCT category FROM guides ORDER BY id')]+names
        for name in names:
            name=clean_category(name or '')
            if name: c.execute('INSERT OR IGNORE INTO categories VALUES(?,?)',(category_key(name),name))

def get(path,uid):
    with store.database(path) as c:
        r=c.execute('SELECT timezone,dismissed_zone FROM user_preferences WHERE user_id=?',(uid,)).fetchone()
    return dict(r) if r else {'timezone':'UTC','dismissed_zone':''}

def save(path,uid,zone,detected):
    valid_zone(zone)
    if detected: valid_zone(detected)
    with store.database(path) as c:
        c.execute('INSERT INTO user_preferences VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET timezone=excluded.timezone,dismissed_zone=excluded.dismissed_zone',(uid,zone,detected))
        store.audit(c,uid,'preferences.timezone',uid,zone)

def categories(path):
    with store.database(path) as c:
        return [r[0] for r in c.execute('SELECT name FROM categories ORDER BY name_key')]

def category(path,uid,value,new_value=''):
    if value=='__new__':
        value=clean_category(new_value)
        if not value: raise ValueError('Enter the new category name.')
    value=clean_category(value)
    if not value: return ''
    key=category_key(value)
    with store.database(path) as c:
        cur=c.execute('INSERT OR IGNORE INTO categories VALUES(?,?)',(key,value))
        if cur.rowcount: store.audit(c,uid,'category.create',value)
        return c.execute('SELECT name FROM categories WHERE name_key=?',(key,)).fetchone()[0]
