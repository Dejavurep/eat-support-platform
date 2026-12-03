import io
import re
import shutil
import sqlite3
import time
import pytest
from portal.web import create_app
from portal import store,ingest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
PW='correct-horse-battery-42'

@pytest.fixture
def app(tmp_path):
    shutil.copy2(ROOT/'tests/fixtures/knowledge.db',tmp_path/'knowledge.db')
    a=create_app({'TESTING':True,'PORTAL_DB':tmp_path/'portal.db','KNOWLEDGE_DB':tmp_path/'knowledge.db','CASE_DB':tmp_path/'dedupe.db','DATA_DIR':tmp_path,'COOKIE_SECURE':False})
    for role,name in [('Super Admin','root'),('Admin','editor'),('User','viewer')]: store.create_user(a.config['PORTAL_DB'],name,PW,role)
    return a

def signin(client,name='root'):
    r=client.get('/login');csrf=re.search(r'name="csrf" value="([^"]+)"',r.text)[1]
    r=client.post('/login',data={'csrf':csrf,'username':name,'password':PW})
    assert r.status_code==302
    return token(client)

def token(client):
    r=client.get('/');return re.search(r'name="csrf" value="([^"]+)"',r.text)[1]

def test_anonymous_health_and_auth(app):
    c=app.test_client()
    assert c.get('/health').json=={'status':'ok'}
    for url in ['/','/users','/knowledge','/audit','/cases','/reports.csv']:
        assert c.get(url).status_code==302
    assert c.post('/login',data={'username':'root','password':PW}).status_code==403

def test_roles_and_csrf(app):
    for name,restricted in [('viewer',['/users','/audit','/knowledge','/cases','/activity','/reports.csv']),('editor',['/users','/audit'])]:
        c=app.test_client();csrf=signin(c,name)
        for path in restricted: assert c.get(path).status_code==403
        assert c.post('/users',data={'csrf':csrf,'username':'intruder','password':PW,'role':'Super Admin'}).status_code==403
        assert c.post('/knowledge/1/archive',data={'csrf':csrf}).status_code==403
        assert c.post('/password',data={}).status_code==403

def test_auth_headers_sessions_logout(app):
    c=app.test_client();csrf=signin(c)
    r=c.get('/');assert "frame-ancestors 'none'" in r.headers['Content-Security-Policy']
    assert r.headers['Cache-Control']=='no-store'
    assert c.get('/users').status_code==200
    assert c.post('/logout',data={'csrf':csrf}).status_code==302
    assert c.get('/users').status_code==302
    signin(c)
    with store.database(app.config['PORTAL_DB']) as db: db.execute('UPDATE sessions SET last_seen=?',(time.time()-1900,))
    assert c.get('/').status_code==302

def test_rate_limit_and_audit(app):
    path=app.config['PORTAL_DB']
    for _ in range(8): assert store.login(path,'root','wrong','1.2.3.4') is None
    assert store.login(path,'root',PW,'5.6.7.8') is None
    with store.database(path) as db:
        assert db.execute("SELECT count(*) FROM audit WHERE action='login.failed'").fetchone()[0]==8
        assert db.execute("SELECT count(*) FROM audit WHERE action='login.throttled'").fetchone()[0]==1

def test_last_superadmin_and_revoke(app):
    c=app.test_client();csrf=signin(c)
    assert c.post('/users/1',data={'csrf':csrf,'role':'User','active':'1'}).status_code==400
    other=app.test_client();signin(other,'editor')
    assert c.post('/users/2',data={'csrf':csrf,'role':'User','active':'1'}).status_code==302
    assert other.get('/').status_code==302
    assert c.post('/users',data={'csrf':csrf,'username':'second','password':PW,'role':'Super Admin'}).status_code==302
    assert c.post('/users/1',data={'csrf':csrf,'role':'User','active':'1'}).status_code==302
    assert c.get('/users').status_code==302

def test_password_change(app):
    c=app.test_client();csrf=signin(c,'viewer')
    assert c.post('/password',data={'csrf':csrf,'current':PW,'password':'short'}).status_code==400
    assert c.post('/password',data={'csrf':csrf,'current':PW,'password':PW+'-new'}).status_code==302
    assert c.get('/').status_code==302
    assert store.login(app.config['PORTAL_DB'],'viewer',PW,'local') is None
    assert store.login(app.config['PORTAL_DB'],'viewer',PW+'-new','local')

def test_upload_review_publish_retrieval_history(app,monkeypatch):
    import knowledge
    monkeypatch.setattr(knowledge,'DB_PATH',app.config['KNOWLEDGE_DB'])
    c=app.test_client();csrf=signin(c,'editor')
    r=c.post('/drafts/new',data={'csrf':csrf,'title':'Quartz Harness Guide','version':'new-ui','category':'Tools','document':(io.BytesIO(b'Quartz harness telemetry enables safe widgets.'),'guide.txt')},content_type='multipart/form-data')
    assert r.status_code==302
    url=r.location;did=int(url.rsplit('/',1)[1]);assert 'Quartz harness' in c.get(url).text
    before=len(knowledge.search_knowledge('quartz harness telemetry'))
    assert c.post(url+'/publish',data={'csrf':csrf}).status_code==302
    found=knowledge.search_knowledge('quartz harness telemetry')
    assert found[0]['title']=='Quartz Harness Guide'
    assert found[0]['url'].startswith('upload:')
    assert c.post(url+'/publish',data={'csrf':csrf}).status_code==400
    with store.database(app.config['PORTAL_DB']) as db: draft=dict(db.execute('SELECT * FROM drafts WHERE id=?',(did,)).fetchone())
    r=c.post(url,data={'csrf':csrf,'updated_at':draft['updated_at'],'title':'Quartz Harness Guide','version':'new-ui','category':'Tools','content':'Quartz harness telemetry updated procedures.'});assert r.status_code==302
    assert c.post(url+'/publish',data={'csrf':csrf}).status_code==302
    gid=found[0]['id']
    assert 'replace' in c.get(f'/knowledge/{gid}/history').text
    assert c.post('/revisions/1/restore',data={'csrf':csrf}).status_code==302
    with store.database(app.config['KNOWLEDGE_DB']) as db:
        assert db.execute('SELECT count(*) FROM guides').fetchone()[0]==103
        assert db.execute('SELECT count(*) FROM guides_fts').fetchone()[0]==103
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    root=app.test_client();rt=signin(root)
    assert root.post(f'/knowledge/{gid}/archive',data={'csrf':rt}).status_code==302
    assert 'archive' in root.get(f'/knowledge/{gid}/history').text
    with store.database(app.config['KNOWLEDGE_DB']) as db: assert db.execute('SELECT count(*) FROM guides').fetchone()[0]==102

def test_edit_guide_xss_conflict_and_invalid_files(app):
    c=app.test_client();csrf=signin(c)
    r=c.post('/knowledge/25/edit',data={'csrf':csrf});assert r.status_code==302
    url=r.location
    with store.database(app.config['PORTAL_DB']) as db: d=dict(db.execute('SELECT * FROM drafts').fetchone())
    form={'csrf':csrf,'updated_at':d['updated_at'],'title':'<script>alert(1)</script>','version':'new-ui','category':'x','content':'<img src=x onerror=alert(1)>'}
    assert c.post(url,data=form).status_code==302
    assert c.post(url,data=form).status_code==409
    html=c.get(url).text;assert '<img src=x' not in html and '&lt;img' in html
    r=c.post('/drafts/new',data={'csrf':csrf,'title':'bad','version':'new-ui','document':(io.BytesIO(b'evil'),'payload.exe')},content_type='multipart/form-data')
    assert r.status_code==400
    assert c.get('/knowledge?q=memu').status_code==200

def test_url_ingestion_is_draft(app,monkeypatch):
    monkeypatch.setattr(ingest,'fetch',lambda url:'Verified page text')
    c=app.test_client();csrf=signin(c,'editor')
    url='https://www.emulatorautomation.com/Documentation/new-ui/test'
    r=c.post('/drafts/new',data={'csrf':csrf,'title':'URL page','version':'new-ui','url':url})
    assert r.status_code==302 and 'Verified page text' in c.get(r.location).text
    with store.database(app.config['KNOWLEDGE_DB']) as db: assert db.execute('SELECT count(*) FROM guides').fetchone()[0]==102

@pytest.mark.parametrize('url',['http://127.0.0.1/a','https://www.emulatorautomation.com@127.0.0.1/Documentation/a','https://example.com/Documentation/a','https://www.emulatorautomation.com:444/Documentation/a','https://www.emulatorautomation.com/other','file:///etc/passwd','https://emulatorautomation.com.evil.org/Documentation/a'])
def test_ssrf_url_rejected(url):
    with pytest.raises(ValueError): ingest.validate_url(url)

def test_ssrf_dns_pinning(monkeypatch):
    monkeypatch.setattr(ingest.socket,'getaddrinfo',lambda *a,**k:[(2,1,6,'',('127.0.0.1',443))])
    with pytest.raises(ValueError): ingest.PublicHTTPS('www.emulatorautomation.com').connect()

def test_extraction_bounds_and_html():
    assert ingest.safe_extract('sample.html',b'<main>Good<script>evil()</script><p>text</p></main>')=='Good\ntext'
    with pytest.raises(ValueError): ingest.extract('x.txt',b'x'*(ingest.MAX_BYTES+1))
    with pytest.raises(ValueError): ingest.extract('x.txt',b'')
    with pytest.raises(ValueError): ingest.safe_extract('broken.pdf',b'not-pdf')

def test_cases_reports_and_audit(app):
    with sqlite3.connect(app.config['CASE_DB']) as c:
        c.executescript('CREATE TABLE support_cases(case_id INTEGER PRIMARY KEY,channel_id INTEGER,opener_id INTEGER,problem_summary TEXT,status TEXT,resolution TEXT,updated_at REAL); CREATE TABLE support_case_events(event_id INTEGER,case_id INTEGER,author_name TEXT,event_type TEXT,content TEXT,created_at REAL);')
        c.execute("INSERT INTO support_cases VALUES(1,10,11,'Issue','open',NULL,?)",(time.time(),))
    c=app.test_client();csrf=signin(c,'editor')
    assert 'Issue' in c.get('/cases').text
    assert c.post('/cases/1',data={'csrf':csrf,'status':'resolved','resolution':'fixed'}).status_code==200
    assert 'fixed' in c.get('/cases/1').text
    assert c.get('/reports.csv').status_code==200
    root=app.test_client();signin(root);assert 'case.update' in root.get('/audit').text

def test_stale_source_draft_cannot_overwrite(app):
    c=app.test_client();csrf=signin(c,'editor')
    one=c.post('/knowledge/25/edit',data={'csrf':csrf}).location
    two=c.post('/knowledge/25/edit',data={'csrf':csrf}).location
    with store.database(app.config['PORTAL_DB']) as db: d=dict(db.execute('SELECT * FROM drafts WHERE id=?',(int(one.rsplit('/',1)[1]),)).fetchone())
    assert c.post(one,data={'csrf':csrf,'updated_at':d['updated_at'],'title':d['title'],'version':'new-ui','category':'test','content':'New approved MEmu instructions.'}).status_code==302
    assert c.post(one+'/publish',data={'csrf':csrf}).status_code==302
    assert c.post(two+'/publish',data={'csrf':csrf}).status_code==400
    with store.database(app.config['KNOWLEDGE_DB']) as db: assert db.execute('SELECT content FROM guides WHERE id=25').fetchone()[0]=='New approved MEmu instructions.'

def test_user_cannot_modify_content(app):
    c=app.test_client();csrf=signin(c,'viewer')
    for url in ['/drafts/new','/drafts/1','/drafts/1/publish','/knowledge/25/edit','/knowledge/25/archive','/revisions/1/restore','/cases/1','/users/2']:
        assert c.post(url,data={'csrf':csrf}).status_code==403

def test_secure_cookie_default(app):
    app.config['COOKIE_SECURE']=True;c=app.test_client();r=c.get('/login')
    cookie=r.headers['Set-Cookie'];assert 'Secure' in cookie and 'HttpOnly' in cookie and 'SameSite=Strict' in cookie

def test_documentx_pdf_extract():
    import zipfile
    import io
    from pypdf import PdfWriter
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z: z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Hello document</w:t></w:r></w:p></w:body></w:document>')
    assert ingest.safe_extract('file.docx',b.getvalue())=='Hello document'
    pdf=PdfWriter();pdf.add_blank_page(100,100);b=io.BytesIO();pdf.write(b)
    with pytest.raises(ValueError): ingest.safe_extract('blank.pdf',b.getvalue())

@pytest.mark.parametrize('status,ctype,data,ok',[(200,'text/html',b'<main>Official documentation text</main>',True),(302,'text/html',b'',False),(200,'application/json',b'{}',False),(200,'text/html',b'x'*(ingest.MAX_BYTES+1),False)])
def test_fetch_response_controls(monkeypatch,status,ctype,data,ok):
    class Fake:
        def __init__(self,*a,**k): pass
        def request(self,*a,**k): pass
        def getresponse(self): return self
        def getheader(self,*a): return ctype
        def read(self,*a): return data
        def close(self): pass
    Fake.status=status;monkeypatch.setattr(ingest,'PublicHTTPS',Fake)
    url='https://www.emulatorautomation.com/Documentation/new-ui/example'
    if ok: assert ingest.fetch(url)=='Official documentation text'
    else:
        with pytest.raises(ValueError): ingest.fetch(url)

def test_text_pdf_and_zip_expansion_limits():
    import zipfile
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
    writer=PdfWriter();page=writer.add_blank_page(200,200)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
    stream=DecodedStreamObject();stream.set_data(b'BT /F1 12 Tf 10 100 Td (EAT knowledge PDF) Tj ET')
    page[NameObject('/Contents')]=writer._add_object(stream)
    b=io.BytesIO();writer.write(b);assert 'EAT knowledge PDF' in ingest.safe_extract('text.pdf',b.getvalue())
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_DEFLATED) as z: z.writestr('word/document.xml',b'A'*(ingest.MAX_BYTES*8+1))
    with pytest.raises(ValueError): ingest.safe_extract('bomb.docx',b.getvalue())

def test_archive_restore_preserves_metadata_and_atomic_audit_mode(app):
    c=app.test_client();csrf=signin(c)
    with store.database(app.config['KNOWLEDGE_DB']) as db:
        before=dict(db.execute('SELECT * FROM guides WHERE id=25').fetchone())
    assert c.post('/knowledge/25/archive',data={'csrf':csrf}).status_code==302
    restored=c.post('/revisions/1/restore',data={'csrf':csrf}).location
    assert c.post(restored+'/publish',data={'csrf':csrf}).status_code==302
    with store.database(app.config['KNOWLEDGE_DB']) as db:
        after=dict(db.execute('SELECT * FROM guides WHERE url=?',(before['url'],)).fetchone())
        assert before['id']==after['id']
        for field in ['description','content','links_json','headings_json','crawled_at']:
            assert before[field]==after[field]
        db.execute('PRAGMA journal_mode=WAL')
    new=c.post('/knowledge/'+str(after['id'])+'/edit',data={'csrf':csrf}).location
    assert c.post(new+'/publish',data={'csrf':csrf}).status_code==400
