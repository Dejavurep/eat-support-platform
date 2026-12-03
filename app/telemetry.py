import logging
import sqlite3
import time
from pathlib import Path

log=logging.getLogger('EAT-Agent')
class Telemetry:
    def __init__(self,path):
        self.path=Path(path)
    def write(self,kind=None,outcome=None,duration_ms=None,document=None):
        try:
            with sqlite3.connect(self.path,timeout=2) as c:
                c.execute('CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY,kind TEXT NOT NULL,outcome TEXT NOT NULL,duration_ms INTEGER,guide_id INTEGER,confidence TEXT,created_at REAL NOT NULL)')
                c.execute('CREATE INDEX IF NOT EXISTS activity_time ON activity(created_at)')
                c.execute('CREATE TABLE IF NOT EXISTS heartbeat(id INTEGER PRIMARY KEY CHECK(id=1),updated_at REAL NOT NULL)')
                c.execute('INSERT INTO heartbeat VALUES(1,?) ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at',(time.time(),))
                if kind:
                    d=document or {}
                    c.execute('INSERT INTO activity(kind,outcome,duration_ms,guide_id,confidence,created_at) VALUES(?,?,?,?,?,?)',(kind,outcome,duration_ms,d.get('id'),d.get('confidence'),time.time()))
        except Exception:
            log.exception('Telemetry write failed')
