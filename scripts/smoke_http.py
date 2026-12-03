#!/usr/bin/env python3
"""Exercise the real WSGI server using disposable data and a random password."""
import http.cookiejar
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from portal import store

def main():
    with tempfile.TemporaryDirectory(prefix='eat-http-') as tmp:
        data=Path(tmp);shutil.copy2(ROOT/'tests/fixtures/knowledge.db',data/'knowledge.db')
        password=secrets.token_urlsafe(24);store.init(data/'portal.db');store.create_user(data/'portal.db','reviewer',password,'Super Admin')
        with socket.socket() as sock: sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        env=dict(os.environ,EAT_DATA_DIR=str(data),EAT_PORTAL_PORT=str(port),EAT_COOKIE_SECURE='0')
        proc=subprocess.Popen([sys.executable,'-m','portal.serve'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            base=f'http://127.0.0.1:{port}';jar=http.cookiejar.CookieJar()
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(jar))
            for _ in range(60):
                try: response=opener.open(base+'/login',timeout=2);break
                except OSError: time.sleep(.1)
            else: raise RuntimeError('Portal did not become ready')
            html=response.read().decode();token=re.search(r'name="csrf" value="([^"]+)"',html)[1]
            response=opener.open(base+'/login',urllib.parse.urlencode({'csrf':token,'username':'reviewer','password':password}).encode(),timeout=5)
            assert response.status==200
            paths=['/','/knowledge','/drafts/new','/users','/audit','/cases','/activity','/password']
            for path in paths:
                with opener.open(base+path,timeout=5) as r:
                    assert r.status==200
                    assert r.headers['Cache-Control']=='no-store'
                    assert 'frame-ancestors' in r.headers['Content-Security-Policy']
                    assert '<!doctype html>' in r.read().decode()
            report={'server':'Waitress, real loopback HTTP','authenticated_pages':len(paths),'status':'pass','external_connections':False}
            (ROOT/'reports/http-smoke.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
        finally:
            proc.terminate()
            try: proc.wait(timeout=10)
            except subprocess.TimeoutExpired: proc.kill();proc.wait()
if __name__=='__main__': main()
