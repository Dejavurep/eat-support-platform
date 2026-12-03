import csv
import io
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path
from flask import Flask, request, g, abort, redirect, url_for, render_template, make_response
from portal import store, ingest, preferences

ROOT=Path(__file__).resolve().parents[1]

def create_app(config=None):
    app=Flask(__name__)
    app.jinja_env.filters['utc_time'] = lambda value: preferences.format_time(value,getattr(g,'timezone','UTC'))
    data=Path(os.environ.get('EAT_DATA_DIR',str(ROOT/'data')))
    app.config.update(DATA_DIR=data,PORTAL_DB=data/'portal.db',KNOWLEDGE_DB=data/'knowledge.db',
                      CASE_DB=data/'dedupe.db',MAX_CONTENT_LENGTH=ingest.MAX_BYTES+65536,
                      COOKIE_SECURE=os.environ.get('EAT_COOKIE_SECURE','1')!='0')
    if config: app.config.update(config)
    store.init(app.config['PORTAL_DB'])
    preferences.init(app.config['PORTAL_DB'],app.config['KNOWLEDGE_DB'])

    def db(): return store.database(app.config['PORTAL_DB'])
    def allowed(role='User'):
        if not g.user: abort(401)
        if role=='Admin' and g.user['role'] not in {'Admin','Super Admin'}: abort(403)
        if role=='Super Admin' and g.user['role']!='Super Admin': abort(403)
    def audit(action,target='',detail=''):
        with db() as c: store.audit(c,g.user['id'] if g.user else None,action,target,detail)
    def case_read(sql,args=()):
        path=Path(app.config['CASE_DB'])
        if not path.exists(): return []
        with store.database(f'file:{path}?mode=ro') as c:
            try: return [dict(r) for r in c.execute(sql,args)]
            except sqlite3.OperationalError as e:
                if 'no such table' in str(e): return []
                raise
    def knowledge_read(sql,args=()):
        path=app.config['KNOWLEDGE_DB']
        with store.database(f'file:{path}?mode=ro') as c:
            return [dict(r) for r in c.execute(sql,args)]
    def attach(c,path,schema):
        if schema not in {'kb','cases'}: raise ValueError('Invalid schema.')
        c.execute('ATTACH DATABASE ? AS '+schema,(str(path),))
        if any(c.execute('PRAGMA '+name+'.journal_mode').fetchone()[0] not in {'delete','truncate','persist'} for name in ['main',schema]):
            raise ValueError('Publishing and case changes require rollback-journal mode for atomic audit logging. Ask the administrator to review the database configuration.')

    def page():
        try: return max(1,min(100000,int(request.args.get('page',1))))
        except ValueError: abort(400)
    def formtext(name,maxlen=500,required=True):
        v=request.form.get(name,'').strip()
        if (required and not v) or len(v)>maxlen: raise ValueError(f'Invalid {name}.')
        return v

    @app.before_request
    def auth():
        g.user=store.session_user(app.config['PORTAL_DB'],request.cookies.get('eat_session',''))
        g.preference=preferences.get(app.config['PORTAL_DB'],g.user['id']) if g.user else {'timezone':'UTC','dismissed_zone':''}
        g.timezone=g.preference['timezone']
        # EAT login recovery candidate 1: keep login and session CSRF separate.
        g.request_id=secrets.token_hex(8)
        if request.endpoint=='login' and g.user:
            # No account/session mutation: a repeated sign-in returns to overview.
            return redirect(url_for('dashboard'),code=303)
        if request.endpoint not in {'login','static','health'} and not g.user:
            return redirect(url_for('login'))
        if request.method=='POST':
            expected=request.cookies.get('eat_login_csrf','') if request.endpoint=='login' else g.user['csrf']
            actual=request.form.get('csrf','')
            if not expected or not actual or len(actual)>256 or not secrets.compare_digest(expected.encode('utf-8'),actual.encode('utf-8')):
                reason='missing_cookie' if not expected else ('missing_form_token' if not actual else 'token_mismatch')
                g.csrf_failure=reason
                # Never record credentials, tokens, cookie values or request bodies.
                app.logger.warning('csrf_rejected request_id=%s endpoint=%s reason=%s authenticated=%s',
                                   g.request_id,request.endpoint,reason,bool(g.user))
                abort(403)

    @app.after_request
    def headers(r):
        r.headers['Content-Security-Policy']="default-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'; object-src 'none'"
        r.headers['X-Content-Type-Options']='nosniff'
        r.headers['Referrer-Policy']='no-referrer'
        r.headers['X-Frame-Options']='DENY'
        r.headers['Cache-Control']='no-store'
        r.headers['X-EAT-Request-ID']=getattr(g,'request_id','')
        if app.config['COOKIE_SECURE']: r.headers['Strict-Transport-Security']='max-age=31536000'
        return r

    @app.errorhandler(ValueError)
    def invalid(e): return render_template('error.html',message=str(e)),400
    @app.errorhandler(413)
    def large(e): return render_template('error.html',message='Upload exceeds 2 MiB.'),413
    @app.errorhandler(sqlite3.IntegrityError)
    def conflict(e): return render_template('error.html',message='Conflicting record. Refresh and try again.'),409
    @app.errorhandler(403)
    def denied(e):
        reference=getattr(g,'request_id','unavailable')
        if getattr(g,'csrf_failure',None):
            message='This form could not be verified. Open the login page again and allow this site to use cookies. Reference: '+reference
        else:
            message='Your account does not have permission for this action. Reference: '+reference
        return render_template('error.html',message=message),403
    @app.errorhandler(500)
    def failed(e): return render_template('error.html',message='Operation failed. Check the service log.'),500

    @app.get('/health')
    def health():
        with db() as c: c.execute('SELECT 1').fetchone()
        knowledge_read('SELECT count(*) FROM guides')
        return {'status':'ok'}

    @app.route('/login',methods=['GET','POST'])
    def login():
        error=None
        if request.method=='POST':
            token=store.login(app.config['PORTAL_DB'],request.form.get('username',''),request.form.get('password',''),request.remote_addr or '')
            if token:
                r=redirect(url_for('dashboard'))
                r.set_cookie('eat_session',token,httponly=True,secure=app.config['COOKIE_SECURE'],samesite='Strict',max_age=28800)
                r.delete_cookie('eat_login_csrf')
                return r
            error='Sign-in failed or temporarily rate limited.'
        # Reuse this browser's login token so a second tab does not invalidate
        # an already open form. Expired/missing cookies still fail closed on POST.
        csrf=request.cookies.get('eat_login_csrf','')
        if len(csrf)!=43 or any(ch not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_' for ch in csrf):
            csrf=secrets.token_urlsafe(32)
        r=make_response(render_template('login.html',csrf=csrf,error=error),401 if error else 200)
        r.set_cookie('eat_login_csrf',csrf,httponly=True,secure=app.config['COOKIE_SECURE'],samesite='Strict',max_age=900)
        return r

    @app.post('/logout')
    def logout():
        with db() as c:
            c.execute('DELETE FROM sessions WHERE token_hash=?',(store.digest(request.cookies.get('eat_session','')),))
            store.audit(c,g.user['id'],'logout')
        r=redirect(url_for('login'));r.delete_cookie('eat_session');return r

    @app.route('/settings',methods=['GET','POST'])
    def settings():
        if request.method=='POST':
            detected=formtext('detected_zone',100,False)
            action=formtext('action',20)
            if action=='keep': zone=g.timezone
            elif action=='switch': zone=preferences.valid_zone(detected)
            elif action=='save': zone=formtext('timezone',100)
            else: raise ValueError('Invalid preference action.')
            preferences.save(app.config['PORTAL_DB'],g.user['id'],zone,detected)
            return redirect(url_for('settings'))
        return render_template('settings.html',zones=preferences.ZONES)

    def category_value():
        allowed('Admin')
        return preferences.category(app.config['PORTAL_DB'],g.user['id'],formtext('category',150,False),formtext('new_category',150,False))

    @app.route('/password',methods=['GET','POST'])
    def password():
        if request.method=='POST':
            if not store.check_password_hash(g.user['password_hash'],request.form.get('current','')):
                raise ValueError('Current password is incorrect.')
            hashed=store.password_hash(request.form.get('password',''))
            with db() as c:
                c.execute('UPDATE users SET password_hash=? WHERE id=?',(hashed,g.user['id']))
                c.execute('DELETE FROM sessions WHERE user_id=?',(g.user['id'],))
                store.audit(c,g.user['id'],'password.change')
            return redirect(url_for('login'))
        return render_template('password.html')

    @app.get('/')
    def dashboard():
        with db() as c:
            outcomes=[dict(r) for r in c.execute("SELECT outcome,count(*) AS total,round(avg(duration_ms)) AS latency_ms FROM activity WHERE kind IN ('direct','proactive','model') AND created_at>? GROUP BY outcome",(time.time()-30*86400,))]
            daily=preferences.daily_counts(c.execute("SELECT created_at FROM activity WHERE kind IN ('direct','proactive') AND created_at>?",(time.time()-30*86400,)),g.timezone)
            heartbeat=c.execute('SELECT updated_at FROM heartbeat WHERE id=1').fetchone()
        counts=case_read('SELECT status,count(*) AS total FROM support_cases GROUP BY status')
        age=round(time.time()-heartbeat[0]) if heartbeat else None
        guides=knowledge_read('SELECT count(*) AS total FROM guides')[0]['total']
        return render_template('dashboard.html',outcomes=outcomes,daily=daily,counts=counts,age=age,guides=guides)

    @app.get('/activity')
    def activity():
        allowed('Admin')
        with db() as c:
            rows=[dict(r) for r in c.execute('SELECT * FROM activity ORDER BY id DESC LIMIT 50 OFFSET ?',((page()-1)*50,))]
        return render_template('table.html',title='Bot activity',rows=rows,page=page())

    @app.route('/cases/<int:case_id>',methods=['GET','POST'])
    def case_detail(case_id):
        allowed('Admin')
        if request.method=='POST':
            status=formtext('status')
            if status not in {'open','investigating','resolved','closed'}: raise ValueError('Invalid case status.')
            resolution=formtext('resolution',1500,False)
            with db() as c:
                attach(c,app.config['CASE_DB'],'cases')
                c.execute('BEGIN IMMEDIATE')
                cur=c.execute('UPDATE cases.support_cases SET status=?,resolution=?,updated_at=? WHERE case_id=?',(status,resolution,time.time(),case_id))
                if not cur.rowcount: abort(404)
                store.audit(c,g.user['id'],'case.update',case_id,status)
        rows=case_read('SELECT * FROM support_cases WHERE case_id=?',(case_id,))
        if not rows: abort(404)
        events=case_read('SELECT * FROM support_case_events WHERE case_id=? ORDER BY created_at,event_id LIMIT 300',(case_id,))
        return render_template('case.html',case=rows[0],events=events)

    @app.get('/cases')
    def cases():
        allowed('Admin');status=request.args.get('status','')
        if status and status not in {'open','investigating','resolved','closed'}: raise ValueError('Invalid status.')
        rows=case_read('SELECT * FROM support_cases WHERE (?="" OR status=?) ORDER BY updated_at DESC LIMIT 50 OFFSET ?',(status,status,(page()-1)*50))
        return render_template('cases.html',rows=rows,page=page(),status=status)

    @app.get('/reports.csv')
    def export():
        allowed('Admin')
        with db() as c:
            rows=preferences.usage_rows(c.execute('SELECT created_at,kind,outcome,duration_ms FROM activity WHERE created_at>?',(time.time()-90*86400,)),g.timezone)
        f=io.StringIO();w=csv.writer(f);w.writerow(['day','kind','outcome','total','latency_ms','timezone']);w.writerows(tuple(r) for r in rows)
        audit('report.export')
        return app.response_class(f.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=eat-usage.csv'})

    @app.route('/users',methods=['GET','POST'])
    def users():
        allowed('Super Admin')
        if request.method=='POST':
            store.create_user(app.config['PORTAL_DB'],formtext('username',80),request.form.get('password',''),formtext('role'),g.user['id'])
            return redirect(url_for('users'))
        with db() as c: rows=[dict(r) for r in c.execute('SELECT id,username,role,active,created_at FROM users ORDER BY id')]
        return render_template('users.html',rows=rows)

    @app.post('/users/<int:uid>')
    def user_update(uid):
        allowed('Super Admin');role=formtext('role');active=int(request.form.get('active','0')=='1')
        if role not in store.ROLES: raise ValueError('Invalid role.')
        hashed=store.password_hash(request.form['password']) if request.form.get('password') else None
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
            if not row: abort(404)
            if row['role']=='Super Admin' and row['active'] and (not active or role!='Super Admin'):
                if c.execute("SELECT count(*) FROM users WHERE role='Super Admin' AND active=1").fetchone()[0]<=1:
                    raise ValueError('Keep at least one active Super Admin.')
            c.execute('UPDATE users SET role=?,active=?,password_hash=COALESCE(?,password_hash) WHERE id=?',(role,active,hashed,uid))
            c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
            store.audit(c,g.user['id'],'user.update',uid,f'{role}; active={active}; reset={bool(hashed)}')
        return redirect(url_for('users'))

    @app.get('/audit')
    def audit_view():
        allowed('Super Admin')
        with db() as c: rows=[dict(r) for r in c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 50 OFFSET ?',((page()-1)*50,))]
        return render_template('table.html',title='Audit log',rows=rows,page=page())

    @app.get('/knowledge')
    def knowledge():
        allowed('Admin');q=request.args.get('q','')[:200]
        total=knowledge_read('SELECT count(*) AS n FROM guides WHERE title LIKE ? OR content LIKE ?',('%'+q+'%','%'+q+'%'))[0]['n']
        pages=max(1,(total+49)//50);current=min(page(),pages)
        rows=knowledge_read('SELECT id,title,version,category,url,updated_at FROM guides WHERE title LIKE ? OR content LIKE ? ORDER BY id LIMIT 50 OFFSET ?',('%'+q+'%','%'+q+'%',(current-1)*50))
        with db() as c: drafts=[dict(r) for r in c.execute('SELECT id,title,status,updated_at,url FROM drafts ORDER BY id DESC LIMIT 100')]
        published_urls={r['url'] for r in knowledge_read('SELECT url FROM guides')}
        for d in drafts:
            if d['status']=='published' and d['url'] not in published_urls: d['status']='archived'
        return render_template('knowledge.html',rows=rows,drafts=drafts,page=current,q=q,total_pages=pages,total=total)

    @app.post('/knowledge/<int:gid>/edit')
    def edit_guide(gid):
        allowed('Admin');rows=knowledge_read('SELECT * FROM guides WHERE id=?',(gid,))
        if not rows: abort(404)
        row=rows[0];now=time.time()
        with db() as c:
            cur=c.execute('INSERT INTO drafts(title,version,category,url,content,author,created_at,updated_at,base_hash,metadata_json) VALUES(?,?,?,?,?,?,?,?,?,?)',(row['title'],row['version'],row['category'] or '',row['url'],row['content'],g.user['id'],now,now,store.guide_hash(row),store.guide_metadata(row)))
            store.audit(c,g.user['id'],'draft.from_guide',gid)
            did=cur.lastrowid
        return redirect(url_for('draft',did=did))

    @app.route('/drafts/new',methods=['GET','POST'])
    def new_draft():
        allowed('Admin')
        if request.method=='POST':
            title=formtext('title',200);version=formtext('version',30)
            if version not in {'new-ui','original'}: raise ValueError('Invalid interface.')
            category=category_value();source=formtext('url',1000,False)
            upload=request.files.get('document')
            if upload and upload.filename:
                if source or request.form.get('content','').strip(): raise ValueError('Choose one source: URL, file or text.')
                content=ingest.safe_extract(upload.filename,upload.read(ingest.MAX_BYTES+1))
            elif source:
                if request.form.get('content','').strip(): raise ValueError('Choose one source: URL, file or text.')
                content=ingest.fetch(source)
            else:
                content=formtext('content',ingest.MAX_TEXT)
            now=time.time()
            # Uploads get an internal, unique URI and are never represented as official URLs.
            url=source or 'upload:'+secrets.token_hex(16)
            if source: ingest.validate_url(source)
            prior=knowledge_read('SELECT * FROM guides WHERE url=?',(url,))
            base_hash=store.guide_hash(prior[0]) if prior else ''
            with db() as c:
                cur=c.execute('INSERT INTO drafts(title,version,category,url,content,author,created_at,updated_at,base_hash,metadata_json) VALUES(?,?,?,?,?,?,?,?,?,?)',(title,version,category,url,content,g.user['id'],now,now,base_hash,store.guide_metadata(prior[0]) if prior else '{}'))
                did=cur.lastrowid;store.audit(c,g.user['id'],'draft.create',did)
            return redirect(url_for('draft',did=did))
        return render_template('draft_new.html',categories=preferences.categories(app.config['PORTAL_DB']))

    @app.route('/drafts/<int:did>',methods=['GET','POST'])
    def draft(did):
        allowed('Admin')
        with db() as c:
            row=c.execute('SELECT * FROM drafts WHERE id=?',(did,)).fetchone()
            if not row: abort(404)
            if request.method=='POST':
                title=formtext('title',200);content=formtext('content',ingest.MAX_TEXT);version=formtext('version',30)
                if version not in {'new-ui','original'}: raise ValueError('Invalid interface.')
                stamp=float(formtext('updated_at'))
                cur=c.execute("UPDATE drafts SET title=?,content=?,version=?,category=?,status='draft',updated_at=? WHERE id=? AND updated_at=?",(title,content,version,category_value(),time.time(),did,stamp))
                if not cur.rowcount: abort(409)
                store.audit(c,g.user['id'],'draft.edit',did)
                return redirect(url_for('draft',did=did))
        published=knowledge_read('SELECT id FROM guides WHERE url=?',(row['url'],))
        display=dict(row)
        if display['status']=='published' and not published: display['status']='archived'
        return render_template('draft.html',draft=display,published_guide=published[0] if published else None,categories=preferences.categories(app.config['PORTAL_DB']))

    @app.post('/drafts/<int:did>/publish')
    def publish(did):
        allowed('Admin')
        with db() as c:
            attach(c,app.config['KNOWLEDGE_DB'],'kb')
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT * FROM drafts WHERE id=?',(did,)).fetchone()
            if not row: abort(404)
            if row['status']!='draft': raise ValueError('Save the draft before publishing again.')
            # Revisions live with the knowledge data and preserve every prior publication.
            c.execute('''CREATE TABLE IF NOT EXISTS kb.guide_revisions(id INTEGER PRIMARY KEY,guide_id INTEGER,
 title TEXT,version TEXT,category TEXT,url TEXT,description TEXT,content TEXT,actor INTEGER,published_at REAL,action TEXT,metadata_json TEXT NOT NULL DEFAULT '{}')''')
            old=c.execute('SELECT * FROM kb.guides WHERE url=?',(row['url'],)).fetchone()
            if store.guide_hash(old)!=row['base_hash']: raise ValueError('Published source changed since this draft was created. Create a fresh edit draft.')
            if old:
                c.execute('INSERT INTO kb.guide_revisions(guide_id,title,version,category,url,description,content,actor,published_at,action,metadata_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(old['id'],old['title'],old['version'],old['category'],old['url'],old['description'],old['content'],g.user['id'],time.time(),'replace',store.guide_metadata(old)))
            meta=json.loads(row['metadata_json'])
            restore_id=meta.get('original_guide_id')
            if old:
                next_id=old['id']
            elif isinstance(restore_id,int) and restore_id>0 and not c.execute('SELECT 1 FROM kb.guides WHERE id=?',(restore_id,)).fetchone():
                next_id=restore_id
            else:
                next_id=c.execute('SELECT max(n)+1 FROM (SELECT COALESCE(max(id),0) AS n FROM kb.guides UNION ALL SELECT COALESCE(max(guide_id),0) FROM kb.guide_revisions)').fetchone()[0]
            c.execute('''INSERT INTO kb.guides(id,title,version,category,url,description,content,updated_at,links_json,headings_json,crawled_at)
 VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET title=excluded.title,version=excluded.version,
 category=excluded.category,content=excluded.content,updated_at=excluded.updated_at''',
 (next_id,row['title'],row['version'],row['category'],row['url'],meta.get('description',''),row['content'],time.strftime('%Y-%m-%d',time.gmtime()),meta.get('links_json'),meta.get('headings_json'),meta.get('crawled_at')))
            gid=c.execute('SELECT id FROM kb.guides WHERE url=?',(row['url'],)).fetchone()[0]
            c.execute('DELETE FROM kb.guides_fts')
            c.execute('INSERT INTO kb.guides_fts(rowid,title,category,version,description,content,url) SELECT id,title,category,version,description,content,url FROM kb.guides')
            c.execute("UPDATE drafts SET status='published',updated_at=?,base_hash=? WHERE id=?",(time.time(),store.guide_hash(row),did))
            store.audit(c,g.user['id'],'knowledge.publish',gid,f'draft={did}')
        return redirect(url_for('knowledge'))

    @app.get('/knowledge/<int:gid>/history')
    def history(gid):
        allowed('Admin')
        try: rows=knowledge_read('SELECT * FROM guide_revisions WHERE guide_id=? ORDER BY id DESC LIMIT 100',(gid,))
        except sqlite3.OperationalError: rows=[]
        return render_template('history.html',rows=rows)

    @app.post('/revisions/<int:rid>/restore')
    def restore_revision(rid):
        allowed('Admin');rows=knowledge_read('SELECT * FROM guide_revisions WHERE id=?',(rid,))
        if not rows: abort(404)
        row=rows[0];now=time.time()
        prior=knowledge_read('SELECT * FROM guides WHERE url=?',(row['url'],))
        base_hash=store.guide_hash(prior[0]) if prior else ''
        with db() as c:
            cur=c.execute('INSERT INTO drafts(title,version,category,url,content,author,created_at,updated_at,base_hash,metadata_json) VALUES(?,?,?,?,?,?,?,?,?,?)',(row['title'],row['version'],row['category'] or '',row['url'],row['content'],g.user['id'],now,now,base_hash,store.guide_metadata(row)))
            store.audit(c,g.user['id'],'revision.to_draft',rid);did=cur.lastrowid
        return redirect(url_for('draft',did=did))

    @app.post('/knowledge/<int:gid>/archive')
    def archive(gid):
        allowed('Super Admin')
        with db() as c:
            attach(c,app.config['KNOWLEDGE_DB'],'kb');c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT * FROM kb.guides WHERE id=?',(gid,)).fetchone()
            if not row: abort(404)
            c.execute('''CREATE TABLE IF NOT EXISTS kb.guide_revisions(id INTEGER PRIMARY KEY,guide_id INTEGER,
 title TEXT,version TEXT,category TEXT,url TEXT,description TEXT,content TEXT,actor INTEGER,published_at REAL,action TEXT,metadata_json TEXT NOT NULL DEFAULT '{}')''')
            c.execute('INSERT INTO kb.guide_revisions(guide_id,title,version,category,url,description,content,actor,published_at,action,metadata_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(gid,row['title'],row['version'],row['category'],row['url'],row['description'],row['content'],g.user['id'],time.time(),'archive',store.guide_metadata(row)))
            c.execute('DELETE FROM kb.guides WHERE id=?',(gid,));c.execute('DELETE FROM kb.guides_fts WHERE url=?',(row['url'],))
            store.audit(c,g.user['id'],'knowledge.archive',gid)
        return redirect(url_for('knowledge'))

    return app
