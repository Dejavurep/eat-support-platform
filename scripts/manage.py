#!/usr/bin/env python3
"""Consolidated offline validation and approval-gated VM deployment."""
import argparse
import hashlib
import json
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SERVICE='eat-phase1.service'

def run(args,**kwargs):
    return subprocess.run([str(a) for a in args],check=True,**kwargs)

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def approved(a):
    if not a.approved: raise SystemExit('Production operation requires --approved after explicit review approval.')

def backup(project,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False);os.chmod(out,0o700)
    manifest={}
    for src in sorted((project/'data').glob('*.db')):
        dest=out/src.name
        with sqlite3.connect(f'file:{src}?mode=ro',uri=True) as c,sqlite3.connect(dest) as d:
            c.backup(d)
            if d.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise RuntimeError('Backup integrity failed')
        os.chmod(dest,0o600);manifest[src.name]=sha(dest)
    for name in ['app','scripts','portal']:
        if (project/name).is_dir(): shutil.copytree(project/name,out/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    if (project/'.env').exists(): shutil.copy2(project/'.env',out/'.env');os.chmod(out/'.env',0o600)
    (out/'SHA256SUMS.json').write_text(json.dumps(manifest,indent=2))
    return out

def original_pids(project):
    found=[]
    for path in Path('/proc').iterdir():
        if not path.name.isdigit(): continue
        try:
            cmd=(path/'cmdline').read_bytes().split(b'\0')
            cwd=(path/'cwd').resolve()
            if cwd==project and any(x.decode(errors='replace') in {'app/bot_v3.py',str(project/'app/bot_v3.py')} for x in cmd):
                # Never stop an independently supervised process behind its supervisor.
                if '.service' in (path/'cgroup').read_text():
                    raise RuntimeError('Original bot is managed by another service; adapt service handover before deployment.')
                found.append(int(path.name))
        except (FileNotFoundError,PermissionError,ProcessLookupError): pass
    return found

def stop_pids(pids):
    for pid in pids:
        try: os.kill(pid,signal.SIGTERM)
        except ProcessLookupError: pass
    end=time.monotonic()+25
    while time.monotonic()<end:
        live=[]
        for pid in pids:
            try:
                if Path(f'/proc/{pid}/stat').read_text().split()[2]!='Z': live.append(pid)
            except FileNotFoundError: pass
        if not live: return
        time.sleep(.25)
    raise RuntimeError('Bot did not stop gracefully; refusing to start a duplicate.')

def unit_path(): return Path.home()/'.config/systemd/user'/SERVICE

def write_unit(project,release):
    # systemd has its own quoting/expansion rules: fail closed on unusual paths.
    for p in (project,release):
        if any(c in str(p) for c in '\n\r%"\\') or ' ' in str(p): raise RuntimeError('Use paths without spaces or systemd metacharacters.')
    unit_path().parent.mkdir(parents=True,exist_ok=True)
    unit_path().write_text(f'''[Unit]
Description=EAT Phase 1 bot and administration portal
After=network-online.target
StartLimitIntervalSec=0
[Service]
Type=simple
WorkingDirectory={release}
ExecStart={release}/.venv/bin/python {release}/scripts/supervise.py --project {project} --release {release}
Restart=on-failure
RestartSec=15
TimeoutStopSec=45
KillMode=control-group
UMask=0077
NoNewPrivileges=true
[Install]
WantedBy=default.target
''')
    run(['systemctl','--user','daemon-reload'])

def check_port_free():
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try: sock.bind(('127.0.0.1',8080))
        except OSError: raise RuntimeError('Loopback port 8080 is in use; refusing an ambiguous portal handover.') from None

def verify(project,require_bot=True,timeout=50):
    end=time.monotonic()+timeout;last='not ready'
    while True:
        try:
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open('http://127.0.0.1:8080/health',timeout=3) as response:
                if json.load(response).get('status')!='ok': raise RuntimeError('Portal not healthy')
            if require_bot:
                with sqlite3.connect(f'file:{project}/data/portal.db?mode=ro',uri=True) as c:
                    row=c.execute('SELECT updated_at FROM heartbeat WHERE id=1').fetchone()
                    if not row or time.time()-row[0]>100: raise RuntimeError('Bot heartbeat stale')
            if require_bot:
                run(['systemctl','--user','is-active','--quiet',SERVICE],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            for file in (project/'data').glob('*.db'):
                with sqlite3.connect(f'file:{file}?mode=ro',uri=True) as c:
                    if c.execute('PRAGMA quick_check').fetchone()[0]!='ok': raise RuntimeError(f'Integrity failure: {file.name}')
            return
        except Exception as e:
            last=str(e)
            if time.monotonic()>=end: raise RuntimeError('Verification failed: '+last)
            time.sleep(1)

def restore_runtime(project,previous):
    subprocess.run(['systemctl','--user','stop',SERVICE],check=False)
    if previous:
        write_unit(project,Path(previous['release']));run(['systemctl','--user','start',SERVICE]);verify(project)
    else:
        subprocess.run(['systemctl','--user','disable',SERVICE],check=False)
        if original_pids(project): return
        logdir=project/'logs';logdir.mkdir(exist_ok=True)
        with open(logdir/'phase1-rollback-bot.log','ab') as out:
            child=subprocess.Popen([str(project/'.venv/bin/python'),'-u','app/bot_v3.py'],cwd=project,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
        time.sleep(2)
        if child.poll() is not None: raise RuntimeError('Original bot restart failed; inspect rollback log.')

def validate():
    run([sys.executable,'-m','compileall','-q','app','portal','scripts','tests'],cwd=ROOT)
    env=dict(os.environ,PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    run([sys.executable,'-m','pytest','-q','tests/unit'],cwd=ROOT,env=env)
    run([sys.executable,'scripts/benchmark.py','--compare'],cwd=ROOT)
    run([sys.executable,'scripts/security_check.py'],cwd=ROOT)
    run([sys.executable,'scripts/smoke_http.py'],cwd=ROOT)
    print('All local checks passed. No Discord or Ollama connection was made.')

def deploy(a):
    approved(a);project=Path(a.project).expanduser().resolve()
    if project==ROOT or ROOT in project.parents: raise RuntimeError('Extract the review package outside the production project tree before deployment.')
    for f in ['app/bot_v3.py','app/knowledge.py','data/knowledge.db','.env','.venv/bin/python']:
        if not (project/f).exists(): raise RuntimeError('Missing production prerequisite: '+f)
    for path in (project/'data').glob('*.db'):
        with sqlite3.connect(f'file:{path}?mode=ro',uri=True) as c:
            mode=c.execute('PRAGMA journal_mode').fetchone()[0]
            if mode not in {'delete','truncate','persist'}:
                raise RuntimeError('Database '+path.name+' uses '+mode+' journal mode; review atomic multi-database audit requirements before activation.')
    # This package intentionally supports the supplied nohup layout. Drift must
    # be reviewed before a handover so intervening work is never overwritten.
    expected=json.loads((ROOT/'docs/input-hashes.json').read_text())
    for name in ['bot_v3.py','knowledge.py']:
        if sha(project/'app'/name)!=expected[name]: raise RuntimeError('Production code drift: '+name+'; review before deployment.')
    run(['systemctl','--user','show-environment'],stdout=subprocess.DEVNULL)
    linger=run(['loginctl','show-user',str(os.getuid()),'-p','Linger','--value'],capture_output=True,text=True).stdout.strip()
    if linger!='yes': raise RuntimeError('Enable user service persistence first: sudo loginctl enable-linger '+os.environ.get('USER','ubuntu'))
    base=project/'.phase1';base.mkdir(mode=0o700,exist_ok=True)
    statepath=base/'state.json';previous=json.loads(statepath.read_text()) if statepath.exists() else None
    if not previous: check_port_free()
    pids=original_pids(project)
    if previous and pids: raise RuntimeError('Legacy bot still running alongside Phase 1; reconcile before deployment.')
    if len(pids)>1: raise RuntimeError('Multiple original bot processes detected; reconcile before deployment.')
    stamp=time.strftime('%Y%m%dT%H%M%SZ',time.gmtime());release=base/'releases'/stamp
    release.parent.mkdir(exist_ok=True)
    shutil.copytree(ROOT,release,ignore=shutil.ignore_patterns('data','.env','.venv*','__pycache__','.pytest_cache','*.pyc'))
    (release/'data').symlink_to(project/'data',target_is_directory=True)
    (release/'.env').symlink_to(project/'.env')
    run([sys.executable,'-m','venv',release/'.venv'])
    python=release/'.venv/bin/python'
    run([python,'-m','pip','install','--disable-pip-version-check','-r',release/'requirements-dev.txt','-c',release/'requirements.lock.txt'])
    # Unit tests always copy the knowledge snapshot; no bot is started here.
    run([python,'-m','pytest','-q','tests/unit'],cwd=release,env=dict(os.environ,PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'))
    run([python,'scripts/security_check.py'],cwd=release)
    run([python,'scripts/smoke_http.py'],cwd=release)
    run([python,'scripts/benchmark.py','--compare'],cwd=release)
    backup_path=backup(project,base/('backup-'+stamp))
    os.chmod(project/'data',0o700)
    os.chmod(project/'.env',0o600)
    for path in (project/'data').glob('*.db'): os.chmod(path,0o600)
    if not (project/'data/portal.db').exists():
        # Interactive password entry is the only setup input; never echo secrets.
        run([python,'-m','portal.cli','create-superadmin',a.username,'--data',project/'data'],cwd=release)
    stopped=False
    try:
        if previous: run(['systemctl','--user','stop',SERVICE])
        else: stop_pids(pids)
        stopped=True
        check_port_free()
        # Clear readiness only after the prior process has stopped.
        with sqlite3.connect(project/'data/portal.db') as c: c.execute('DELETE FROM heartbeat')
        write_unit(project,release);run(['systemctl','--user','enable','--now',SERVICE])
        verify(project)
        state={'release':str(release),'backup':str(backup_path),'previous':previous,'activated_at':time.time()}
        statepath.write_text(json.dumps(state,indent=2));os.chmod(statepath,0o600)
        print('Deployment verified. Portal: http://127.0.0.1:8080 through SSH tunnel.')
        print('Rollback: python3 '+str(ROOT/'scripts/manage.py')+' rollback --approved --project '+str(project))
    except BaseException:
        if stopped: restore_runtime(project,previous)
        raise

def main():
    p=argparse.ArgumentParser();p.add_argument('command',choices=['validate','backup','deploy','verify','rollback'])
    p.add_argument('--project',default=str(Path.home()/'eat-discord-agent'));p.add_argument('--approved',action='store_true');p.add_argument('--username',default='mustafa');p.add_argument('--out')
    a=p.parse_args();project=Path(a.project).expanduser().resolve()
    if a.command=='validate': validate()
    elif a.command=='deploy': deploy(a)
    elif a.command=='verify': verify(project);print('Portal, bot heartbeat and database integrity verified.')
    elif a.command=='backup':
        approved(a)
        if not a.out: raise SystemExit('--out is required')
        print(backup(project,Path(a.out).expanduser()))
    else:
        approved(a);statepath=project/'.phase1/state.json';state=json.loads(statepath.read_text())
        # Roll back code/services only. New knowledge and support records survive.
        restore_runtime(project,state['previous'])
        if state['previous']: statepath.write_text(json.dumps(state['previous'],indent=2))
        else: statepath.unlink()
        print('Runtime rolled back. Production databases preserved; backup: '+state['backup'])

if __name__=='__main__':
    try: main()
    except (RuntimeError,subprocess.CalledProcessError) as e: raise SystemExit(str(e))
