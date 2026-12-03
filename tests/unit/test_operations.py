import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from types import SimpleNamespace as NS
import pytest
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('manage',ROOT/'scripts/manage.py');manage=importlib.util.module_from_spec(spec);spec.loader.exec_module(manage)

@pytest.fixture
def project(tmp_path):
    p=tmp_path/'production';(p/'app').mkdir(parents=True);(p/'data').mkdir();(p/'logs').mkdir()
    shutil.copy2(ROOT/'tests/fixtures/knowledge.db',p/'data/knowledge.db')
    (p/'.env').write_text('OLLAMA_MODEL=unchanged-model\nDISCORD_BOT_TOKEN=test-only\n')
    (p/'app/bot_v3.py').write_text('original code')
    return p

def test_online_backup_preserves_snapshot_and_permissions(project,tmp_path):
    path=project/'data/dedupe.db'
    with sqlite3.connect(path) as c:
        c.execute('PRAGMA journal_mode=WAL');c.execute('CREATE TABLE sample(id INTEGER PRIMARY KEY,value TEXT)');c.execute("INSERT INTO sample(value) VALUES('production')")
    out=manage.backup(project,tmp_path/'backup')
    with sqlite3.connect(out/'dedupe.db') as c: assert c.execute('SELECT value FROM sample').fetchone()[0]=='production'
    assert (out/'.env').read_text()==(project/'.env').read_text()
    assert (out/'.env').stat().st_mode&0o777==0o600
    assert out.stat().st_mode&0o777==0o700
    manifest=json.loads((out/'SHA256SUMS.json').read_text())
    assert all(manage.sha(out/name)==digest for name,digest in manifest.items())
    with pytest.raises(FileExistsError): manage.backup(project,out)

def test_production_commands_require_approval():
    for action in ['deploy','backup','rollback']:
        r=subprocess.run([sys.executable,str(ROOT/'scripts/manage.py'),action],capture_output=True,text=True)
        assert r.returncode!=0 and 'requires --approved' in r.stderr

def test_unit_generation_and_previous_release_rollback(project,tmp_path,monkeypatch):
    calls=[];unit=tmp_path/'eat.service'
    monkeypatch.setattr(manage,'unit_path',lambda:unit)
    monkeypatch.setattr(manage,'run',lambda args,**kw:calls.append(list(map(str,args))))
    monkeypatch.setattr(manage.subprocess,'run',lambda args,**kw:calls.append(list(map(str,args))))
    monkeypatch.setattr(manage,'verify',lambda p: calls.append(['verified']))
    release=tmp_path/'release';release.mkdir()
    old_hash=manage.sha(project/'data/knowledge.db')
    manage.write_unit(project,release)
    text=unit.read_text();assert 'Restart=on-failure' in text and 'KillMode=control-group' in text and '--project' in text
    manage.restore_runtime(project,{'release':str(release)})
    assert ['systemctl','--user','stop','eat-phase1.service'] in calls
    assert ['systemctl','--user','start','eat-phase1.service'] in calls
    assert calls[-1]==['verified']
    assert manage.sha(project/'data/knowledge.db')==old_hash

def test_original_process_stop_and_rollback_restart(project,monkeypatch):
    # Real disposable process using the exact legacy launch layout. No Discord.
    (project/'app/bot_v3.py').write_text('import time\nwhile True: time.sleep(1)\n')
    (project/'.venv/bin').mkdir(parents=True);(project/'.venv/bin/python').symlink_to(sys.executable)
    proc=subprocess.Popen([sys.executable,'app/bot_v3.py'],cwd=project)
    try:
        assert proc.pid in manage.original_pids(project)
        manage.stop_pids([proc.pid]);proc.wait(timeout=3)
        monkeypatch.setattr(manage.subprocess,'run',lambda *a,**k:None)
        manage.restore_runtime(project,None)
        restarted=manage.original_pids(project)
        assert len(restarted)==1 and restarted[0]!=proc.pid
        manage.stop_pids(restarted)
    finally:
        if proc.poll() is None: proc.terminate();proc.wait(timeout=3)
        for pid in manage.original_pids(project):
            try: os.kill(pid,15)
            except ProcessLookupError: pass

def test_source_integrity_fixture_hash():
    hashes=json.loads((ROOT/'docs/input-hashes.json').read_text())
    assert manage.sha(ROOT/'tests/fixtures/knowledge.db')==hashes['knowledge.db']
    assert manage.sha(ROOT/'tests/benchmark/questions.json')==hashes['questions.json']

@pytest.mark.parametrize('fail_verification',[False,True])
def test_full_activation_or_failure_restores_previous_runtime(tmp_path,monkeypatch,fail_verification):
    from portal import store
    project=tmp_path/'live';(project/'app').mkdir(parents=True);(project/'data').mkdir();(project/'.venv/bin').mkdir(parents=True)
    for name in ['bot_v3.py','knowledge.py']: shutil.copy2(ROOT/'docs/baseline'/name,project/'app'/name)
    shutil.copy2(ROOT/'tests/fixtures/knowledge.db',project/'data/knowledge.db')
    (project/'.venv/bin/python').symlink_to(sys.executable);(project/'.env').write_text('OLLAMA_MODEL=preserve_this\n')
    original_env=(project/'.env').read_bytes();original_db=manage.sha(project/'data/knowledge.db')
    calls=[];restores=[]
    def fake_run(args,**kwargs):
        args=list(map(str,args));calls.append(args)
        if args[0]=='loginctl': return NS(stdout='yes\n')
        if args[1:3]==['-m','venv']:
            v=Path(args[3]);(v/'bin').mkdir(parents=True);(v/'bin/python').symlink_to(sys.executable)
        if 'portal.cli' in args:
            store.init(project/'data/portal.db');store.create_user(project/'data/portal.db','mustafa','test-password-long','Super Admin')
        return NS(stdout='')
    monkeypatch.setattr(manage,'run',fake_run)
    monkeypatch.setattr(manage,'original_pids',lambda p:[])
    monkeypatch.setattr(manage,'check_port_free',lambda:None)
    monkeypatch.setattr(manage,'write_unit',lambda *a:None)
    monkeypatch.setattr(manage,'restore_runtime',lambda p,old:restores.append(old))
    def check(p):
        if fail_verification: raise RuntimeError('injected readiness failure')
    monkeypatch.setattr(manage,'verify',check)
    args=NS(approved=True,project=str(project),username='mustafa')
    if fail_verification:
        with pytest.raises(RuntimeError,match='injected'): manage.deploy(args)
        assert restores==[None] and not (project/'.phase1/state.json').exists()
    else:
        manage.deploy(args);state=json.loads((project/'.phase1/state.json').read_text())
        assert Path(state['backup']).exists() and state['previous'] is None
        assert not restores
    assert (project/'.env').read_bytes()==original_env
    assert manage.sha(project/'data/knowledge.db')==original_db
    assert (project/'app/bot_v3.py').read_bytes()==(ROOT/'docs/baseline/bot_v3.py').read_bytes()
    assert any('enable' in c for c in calls)

def test_supervisor_restarts_pair_after_unexpected_clean_child_exit(tmp_path):
    project=tmp_path/'project';project.mkdir();(project/'data').mkdir();(project/'.env').write_text('OLLAMA_MODEL=preserved\n')
    release=tmp_path/'release';(release/'app').mkdir(parents=True);(release/'portal').mkdir()
    (release/'app/bot_v3.py').write_text('raise SystemExit(0)\n')
    (release/'portal/__init__.py').write_text('')
    (release/'portal/serve.py').write_text('import time\ntime.sleep(30)\n')
    r=subprocess.run([sys.executable,str(ROOT/'scripts/supervise.py'),'--project',str(project),'--release',str(release)],capture_output=True,text=True,timeout=8)
    assert r.returncode==1
