"""Two fixed accounts, no external identity provider. Run init from a private TTY."""
import argparse
from contextlib import contextmanager, closing
import hashlib
import hmac
import ipaddress
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import sys
import time

USERS = ('udit', 'aman')
TTL = 7*86400
COOKIE = '__Host-trinity'
PREFIX = '/api/trinity-v2/auth/'


def enabled():
    return any(os.getenv(k) for k in ('TRINITY_AUTH_DIR','TRINITY_ACCOUNTS_DIR')) or os.getenv('TRINITY_TWO_USER')=='1'


def private(path):
    return (not path.is_symlink() and path.stat().st_uid==os.getuid()
            and not path.stat().st_mode & 0o077 and not path.resolve().is_relative_to('/var/www'))


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def secret(prefix):
    if prefix=='SETUP':
        return ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(16))
    return prefix+'-'+secrets.token_urlsafe(24)


def password(value, salt):
    return hashlib.scrypt(value.encode(),salt=salt,n=32768,r=8,p=1,maxmem=67108864)


def check_sqlite_sidecars(file):
    # SQLite inherits the private DB mode. Reject unsafe pre-existing sidecars
    # rather than chmod a potentially linked file. A sidecar may disappear
    # between operations as another connection commits.
    for suffix in ('-journal','-wal','-shm'):
        path=Path(str(file)+suffix)
        try:
            info=path.lstat()
        except FileNotFoundError:
            continue
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid()
                or stat.S_IMODE(info.st_mode)!=0o600):
            raise PermissionError('Unsafe SQLite auxiliary file')


def rate_keys(user,action,headers):
    # The dedicated loopback HTTP listener is only exposed through Nginx,
    # which overwrites X-Trinity-Client-IP with its actual peer address.
    try:
        client=str(ipaddress.ip_address(headers.get('X-Trinity-Client-IP','127.0.0.1')))
    except ValueError:
        client='unknown'
    fingerprint=digest(client)
    return ('v2:'+user+':'+action+':'+fingerprint, 'v2:ip:'+fingerprint)


@contextmanager
def transaction(init=False,root=None,read_only=False):
    directory=root/'auth' if root else Path(os.environ['TRINITY_AUTH_DIR'])
    accounts=root/'accounts' if root else Path(os.environ['TRINITY_ACCOUNTS_DIR'])
    file=directory/'users.sqlite3'
    if not directory.is_absolute() or not accounts.is_absolute() or any(
            path.resolve().is_relative_to(Path(__file__).resolve().parent) for path in (accounts,directory)):
        raise PermissionError("Keep account data outside the application")
    if init:
        if accounts.exists() and any(accounts.iterdir()):
            raise FileExistsError("Restore existing identities before using populated accounts")
        directory.mkdir(mode=0o700,parents=True,exist_ok=True)
        accounts.mkdir(mode=0o700,parents=True,exist_ok=True)
        if not private(directory) or not private(accounts) or directory.resolve()==accounts.resolve():
            raise PermissionError('Use separate private folders')
        os.close(os.open(file,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600))
    if not private(directory) or not private(file) or not private(accounts) or directory.resolve()==accounts.resolve():
        raise PermissionError('Check authentication permissions')
    check_sqlite_sidecars(file)
    # mode=rw deliberately permits hot-journal recovery; query_only enforces
    # read-only SQL without reserving SQLite's single writer for session checks.
    with closing(sqlite3.connect(file.as_uri()+'?mode=rw',uri=True,timeout=15)) as db,db:
        db.row_factory=sqlite3.Row
        if read_only:
            db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN' if read_only else 'BEGIN IMMEDIATE')
        yield db


def initialize(root=None):
    with transaction(True,root) as db:
        db.execute('CREATE TABLE migration(owner TEXT PRIMARY KEY)')
        db.execute('CREATE TABLE users(id TEXT PRIMARY KEY,setup TEXT,salt BLOB,pw BLOB,recovery TEXT,pair TEXT,until INTEGER,chat TEXT UNIQUE)')
        db.execute('CREATE TABLE sessions(token TEXT PRIMARY KEY,user TEXT,expires INTEGER)')
        db.execute('CREATE TABLE failures(k TEXT PRIMARY KEY,n INTEGER,until INTEGER)')
        codes={u:secret('SETUP') for u in USERS}
        db.executemany('INSERT INTO users(id,setup) VALUES(?,?)',[(u,digest(c)) for u,c in codes.items()])
        return codes


def registered():
    with transaction(read_only=True) as db:
        return {r['id']:r['chat'] for r in db.execute('SELECT id,chat FROM users WHERE pw IS NOT NULL') if r['id'] in USERS}


def link(code,chat):
    if not re.fullmatch('[1-9][0-9]{0,19}',chat):
        return False
    with transaction() as db:
        if db.execute('SELECT 1 FROM users WHERE chat=?',(chat,)).fetchone():
            return False
        return db.execute('UPDATE users SET pair=NULL,until=NULL,chat=? WHERE pair=? AND until>?',
                          (chat,digest(code),time.time())).rowcount==1


def revoke(db,user):
    db.execute('DELETE FROM sessions WHERE user=?',(user,))
    db.execute('UPDATE users SET pair=NULL,until=NULL WHERE id=?',(user,))


def reset(user):
    with transaction() as db:
        revoke(db,user)
        code=secret('SETUP')
        db.execute('UPDATE users SET setup=?,salt=NULL,pw=NULL,recovery=NULL,chat=NULL WHERE id=?',(digest(code),user))
        db.execute('DELETE FROM failures WHERE k=? OR k LIKE ?',(user,'v2:'+user+':%'))
        return code


def session(db,headers,csrf=False):
    jar=SimpleCookie()
    jar.load(headers.get('Cookie',''))
    if COOKIE not in jar:
        return None
    token=jar[COOKIE].value
    row=db.execute('SELECT user FROM sessions WHERE token=? AND expires>?',(digest(token),time.time())).fetchone()
    if not row or row[0] not in USERS:
        return None
    key=digest('csrf:'+token)
    if csrf and not hmac.compare_digest(key,headers.get('X-Trinity-CSRF','')):
        return None
    return dict(authenticated=True,user=row[0],csrf=key)


def same(headers,write):
    origin=os.environ.get('TRINITY_PUBLIC_ORIGIN','')
    return (origin.startswith('https://') and headers.get('Host')=='127.0.0.1:8765'
            and headers.get('Sec-Fetch-Site')=='same-origin'
            and headers.get('Origin','' if write else origin)==origin)


def change(db,action,h,body):
    now=int(time.time())
    fail=(403,{'error':'Check your credentials or code.'},None)
    user=body.get('user','')
    value=body.get('password','')
    code=body.get('code','')
    if not all(isinstance(x,str) for x in (user,value,code,body.get('current',''))):
        return fail
    if action in ('logout','change-password','telegram-pair','telegram-unlink'):
        s=session(db,h,True)
        if not s:
            return 401,{'error':'Sign in again.'},None
        user=s['user']
        if action=='logout':
            jar=SimpleCookie()
            jar.load(h['Cookie'])
            db.execute('DELETE FROM sessions WHERE token=?',(digest(jar[COOKIE].value),))
            return 200,{},''
        if action=='telegram-unlink':
            db.execute('UPDATE users SET pair=NULL,until=NULL,chat=NULL WHERE id=?',(user,))
            return 200,{},None
        if action=='telegram-pair':
            pair=secret('PAIR')
            db.execute('UPDATE users SET pair=?,until=? WHERE id=?',(digest(pair),now+600,user))
            return 200,{'pair':pair},None
    if user not in USERS or action not in ('login','register','recover','change-password'):
        return fail
    # Continue accepting existing PINs for login only; new credentials
    # must meet the password policy. No forced reset during deployment.
    if not (12<=len(value)<=128 or (action=='login' and re.fullmatch("[0-9]{8}",value))):
        return 400,{'error':'Use 12–128 characters for a new password.'},None
    if action=='change-password' and not 8<=len(body.get('current',''))<=128:
        return fail
    key,ipkey=rate_keys(user,action,h)
    db.execute('DELETE FROM failures WHERE until<=?',(now,))
    limit,iplimit=[db.execute('SELECT n,until FROM failures WHERE k=?',(k,)).fetchone()
                   for k in (key,ipkey)]
    if (limit and limit['n']>=5) or (iplimit and iplimit['n']>=20):
        return 429,{'error':'Try again in 15 minutes from this connection.'},None
    r=db.execute('SELECT * FROM users WHERE id=?',(user,)).fetchone()
    if action in ('login','change-password'):
        candidate=password(value if action=='login' else body.get("current",""),r['salt'] or bytes(16))
        ok=hmac.compare_digest(candidate,r['pw'] or bytes(64))
    elif action in ('register','recover'):
        expected=r['setup'] if action=='register' else r['recovery']
        ok=bool(expected) and hmac.compare_digest(expected,digest(code))
    else:
        return fail
    if not ok:
        for k,old in ((key,limit),(ipkey,iplimit)):
            # Fixed failure window; rejected attempts do not extend a lock.
            db.execute('REPLACE INTO failures VALUES(?,?,?)',
                       (k,old['n']+1 if old else 1,old['until'] if old else now+900))
        return fail
    db.execute('DELETE FROM failures WHERE k=?',(key,))
    if action=='login':
        token=secrets.token_urlsafe(32)
        db.execute('DELETE FROM sessions WHERE expires<=?',(now,))
        db.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(token),user,now+TTL))
        return 200,{'user':user},token
    revoke(db,user)
    salt=secrets.token_bytes(16)
    db.execute('UPDATE users SET setup=NULL,salt=?,pw=? WHERE id=?',(salt,password(value,salt),user))
    if action=='change-password':
        return 200,{},''
    if action=='recover':
        db.execute('UPDATE users SET chat=NULL WHERE id=?',(user,))
    recovery=secret('REC')
    db.execute('UPDATE users SET recovery=? WHERE id=?',(digest(recovery),user))
    return 200,{'recovery':recovery},''


def endpoint(handler,write):
    h=handler.headers
    action=handler.path[len(PREFIX):]
    try:
        if not enabled() or h.get('Host')!='127.0.0.1:8765':
            return handler.js(403,{})
        if not write and action in ('session','check'):
            with transaction(read_only=True) as db:
                s=session(db,h)
            if action=='check':
                return handler.js(200 if s else 401,{})
            if not same(h,False):
                return handler.js(403,{})
            return handler.js(200,s or {'authenticated':False})
        if not write or not same(h,True) or h.get('X-Trinity-Action')!='auth-v2':
            return handler.js(403,{})
        size=h.get_all('Content-Length',[])
        if (len(size)!=1 or not size[0].isdigit() or not 0<int(size[0])<=4096
                or h.get('Transfer-Encoding') or h.get('Content-Type')!='application/json'):
            return handler.js(400,{})
        body=json.loads(handler.rfile.read(int(size[0])))
        if not isinstance(body,dict):
            return handler.js(400,{})
        with transaction() as db:
            status,result,token=change(db,action,h,body)
        if token is not None:
            handler.cookie=f'{COOKIE}={token}; Path=/; Max-Age={TTL if token else 0}; Secure; HttpOnly; SameSite=Lax'
        return handler.js(status,result)
    except Exception:
        return handler.js(503,{'error':'Account service unavailable'})


if __name__=='__main__':
    os.umask(0o077)
    cli=argparse.ArgumentParser()
    cli.add_argument('command',choices=['init','list','break-glass','pending-codes'])
    cli.add_argument('--user',choices=USERS)
    args=cli.parse_args()
    if args.command=='list':
        active=registered()
        for u in USERS:
            print(u,'registered' if u in active else 'pending')
    elif not sys.stdout.isatty():
        sys.exit('Use a private terminal for one-time codes')
    elif args.command=='pending-codes':
        codes={}
        with transaction() as db:
            for u in USERS:
                code=secret('SETUP')
                if db.execute('UPDATE users SET setup=? WHERE id=? AND pw IS NULL AND setup IS NOT NULL',(digest(code),u)).rowcount:
                    codes[u]=code
        for u in USERS:
            print(u,codes.get(u,'already registered'))
    elif args.command=='init':
        for u,c in initialize().items():
            print(u,c)
    elif args.user:
        print(args.user,reset(args.user))
    else:
        cli.error('Specify --user')
