import argparse
import getpass
import os
from pathlib import Path
from portal import store

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['create-superadmin','reset-password']);p.add_argument('username');p.add_argument('--data',default=os.environ.get('EAT_DATA_DIR',str(Path(__file__).resolve().parents[1]/'data')))
    a=p.parse_args();db=Path(a.data)/'portal.db';store.init(db)
    password=getpass.getpass('Password (14+ characters): ')
    if password!=getpass.getpass('Repeat password: '): raise SystemExit('Passwords differ.')
    if a.command=='create-superadmin':
        store.create_user(db,a.username,password,'Super Admin')
    else:
        hashed=store.password_hash(password)
        with store.database(db) as c:
            row=c.execute('SELECT id FROM users WHERE username=?',(a.username.lower(),)).fetchone()
            if not row: raise SystemExit('User not found.')
            c.execute('UPDATE users SET password_hash=?,active=1 WHERE id=?',(hashed,row[0]))
            c.execute('DELETE FROM sessions WHERE user_id=?',(row[0],))
            store.audit(c,None,'password.cli_reset',row[0])
    print('Account updated.')
