"""Read an already staged TM V2 candidate. No activation or production writes.
For the PC comparison, python review_v2_stage.py --pc trinity_v2_panel_data.js
"""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile
import traceback

MANIFEST = 'c660a21debc6d9d89b2beeef6a91f148ef130df8d1edc5d66ea0e36b9f14bb32'
BROWSER = '7cd075a40a3f3db11655c62fd11ddff30a7718317afe6d0e16f65cf567b8a29d'
BASE = Path.home()/'Trinity'
WEB = Path('/var/www/trinity-live')
CURRENT = WEB/'current'


class Check(Exception):
    pass


def need(condition, reason):
    if not condition:
        raise Check(reason)


def digest(p):
    with p.open('rb') as f:
        h = hashlib.sha256()
        for chunk in iter(lambda:f.read(1048576), b''):
            h.update(chunk)
        return h.hexdigest()


def panel(path):
    raw = path.read_text(encoding='utf-8-sig').strip()
    match = re.fullmatch(r'window\.STRATEGY_G_PANEL_DATA\s*=\s*(.*?)\s*;?',raw,re.S)
    need(match, 'wrong panel format')
    p = json.loads(match[1])
    need(p.get('strategy')=='trinity-v2-rs40-ema30-075' and p.get('verified') is True
         and not any(p.get(k) for k in ['preview','retained','adjustedSymbols','refreshIssue']),
         'verified TM V2 panel required')
    need(re.fullmatch(r'\d{4}-\d\d-\d\d',p['date']), 'invalid date')
    return p


def fingerprint(p):
    rows = [{k:r[k] for k in ('symbol','sector','priority')} for r in p['ranked']]
    raw = json.dumps(rows,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def rank_check(p):
    def tier(r):
        if r['state']=='emerging' and r.get('earlyPlan'):
            return 1
        return dict(ready=0,watch=2,emerging=3,independent=4)[r['state']]
    def key(r):
        return tier(r),-r['priority'],-r['reason']['score'],-r['rs'],r['symbol']
    rows = p['ranked']
    need(rows==sorted(rows,key=key),'tier or sort discrepancy')
    picked,seen,names = [],set(),set()
    for i,r in enumerate(rows,1):
        sym = r['symbol']
        need(re.fullmatch(r'[A-Z0-9&._-]{1,40}',sym) and sym not in names and i==r['rank'],'symbol or rank')
        names.add(sym)
        parts = r['reason']['parts']
        total = math.fsum(parts[k] for k in ('rs','peers','respect','stability','macro'))
        need(math.isfinite(total) and abs(min(100,max(0,total))-r['priority'])<1e-9,'priority sum')
        price = p['prices'][sym]
        need(price['fresh'] and all(math.isfinite(price[k]) and price[k]>0 for k in ('close','ema20','ema30')),'stale price')
        if len(picked)<3 and r['sector'] and r['sector'] not in seen:
            seen.add(r['sector'])
            tag = 'early plan' if tier(r)==1 else r['state']
            picked.append(f"{sym} {tag} {r['priority']:.4f}")
    return f"PASS {len(rows)} on {p['date']} | "+', '.join(picked)


def weights(app,p):
    raw = (app/'strategy_g_panel_data.js').read_text(encoding='utf-8-sig')
    scanner = json.loads(raw.split('=',1)[1].strip().rstrip(';'))
    need(scanner.get('verified') and scanner['date']==p['date'] and not scanner.get('preview')
         and not scanner.get('retained'),'unverified scanner')
    inputs = {r['symbol']:r for r in scanner['ranked'] if p['prices'].get(r['symbol'],{}).get('fresh')}
    need(len(inputs)==len(p['ranked']),'candidate count')
    for row in p['ranked']:
        before = inputs.pop(row['symbol'])
        for field in ('sector','state','rs','earlyPlan'):
            need(before.get(field)==row.get(field),'candidate identity or tier')
        parts = before['reason']['parts']
        expected = math.fsum([parts['rs']*40/25,parts['peers']*25/30,parts['respect']*20/25,
                              parts['stability']*15/20,parts['macro']])
        need(math.isfinite(expected) and abs(min(100,max(0,expected))-row['priority'])<1e-9,'component weights')
    return 'PASS independent 40/25/20/15 and macro check'


def review():
    need(re.fullmatch('review-v2-[a-z0-9_]+',review_dir.name) and review_dir.parent==BASE
         and not review_dir.is_symlink(),'invalid review folder')
    summary = (review_dir/'summary.txt').read_text()
    match = re.search(r'^Stage \| PASS (slot-[a-z0-9_]+) \|',summary,re.M)
    need(match and 'STAGING PASSED | NO ACTIVATION' in summary,'missing successful stage')
    slot = BASE/'v2'/match[1]
    need(slot.resolve()==slot and slot.resolve()!=(BASE/'v2/current').resolve(),'review only inactive slot')
    app = slot/'app'
    meta = app/'ops/v2-release.json'
    need(digest(meta)==MANIFEST,'release mismatch')
    for name,h in json.loads(meta.read_text())['files'].items():
        f = app/name
        need(f.resolve()==f and digest(f)==h,'changed release files')
    record = json.loads((slot/'web.json').read_text())
    site = Path(record['site'])
    need(site.parent==WEB and site.name.startswith('release-tmv2-') and site.resolve()==site
         and site!=CURRENT.resolve() and site.is_dir(),'not an inactive site')
    files = {}
    for path in site.rglob('*'):
        need(not path.is_symlink(),'linked asset')
        if path.is_file():
            files[str(path.relative_to(site))]=digest(path)
    need(files==record['files'],'staged site changed')
    p = panel(site/'trinity_v2_panel_data.js')
    comparison = json.loads((review_dir/'compare.json').read_text())
    need(record['day']==p['date']==comparison['date'] and fingerprint(p)==comparison['ranking_sha256'],
         'staging fingerprint mismatch')
    return app,site,p


def account_test(temp):
    # Use an ephemeral loopback listener and two independent HTTP clients.
    from http.client import HTTPConnection
    from threading import Thread
    from uuid import uuid4
    import trinity_free_quotes as api
    from trinity_ledger import Ledger
    from unittest.mock import patch
    key = temp/'test.key'
    key.write_bytes(os.urandom(32))
    key.chmod(0o600)
    env = dict(TRINITY_LEDGER_KEY=str(key),TRINITY_LEDGER_DIR=str(temp/'ledger'),
               TRINITY_PUBLIC_ORIGIN='https://test.invalid',TRINITY_LEDGER_OWNER='qa')
    headers = {'Host':'127.0.0.1:8765','X-Trinity-Owner':'qa','Origin':'https://test.invalid',
               'X-Trinity-Action':'ledger-v2','Sec-Fetch-Site':'same-origin','Content-Type':'application/json'}
    class TestHandler(api.Handler):
        def do_GET(self):
            if self.path!='/api/trinity-v2/ledger':
                return self.send_error(404)
            super().do_GET()
    with patch.dict(os.environ,env), api.ThreadingHTTPServer(('127.0.0.1',0),TestHandler) as server:
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        def request(code,op=None,extra=None):
            c=HTTPConnection(*server.server_address,timeout=8)
            try:
                c.request('GET' if op is None else 'POST','/api/trinity-v2/ledger',
                          json.dumps(op) if op else None,{**headers,**(extra or {})})
                response=c.getresponse()
                need(response.status==code, f'expected {code}, got {response.status}')
                return json.loads(response.read())
            finally:
                c.close()
        try:
            request(403,extra={'X-Trinity-Owner':'other'})
            need(request(200)['revision']==0,'expected empty fixture')
            op=dict(revision=0,id=uuid4().hex,event=dict(type='capital',amount=45000,
                    date='2026-12-14',reference='qa-capital'))
            request(403,op,{'Origin':'https://other.invalid'})
            snap=request(200,op)
            need(request(200,op)==snap and snap['revision']==1,'retry')
            request(409,dict(op,id=uuid4().hex))
            need(request(200)==snap and snap['cash']==45000,'client sync')
            need(request(200,extra={'X-Trinity-Revision':'1'})=={'unchanged':True},'revision poll')
            db=Ledger(temp/'restore',key.read_bytes())
            db.restore(temp/'ledger/actual-v2.enc')
            need(db.snapshot()==snap,'encrypted restore mismatch')
        finally:
            server.shutdown()
            thread.join()
    return 'PASS isolated HTTP sync, owner checks, conflict, retry and encrypted restore'


def prestart():
    raw=sp.check_output(['systemctl','show','trinity-refresh.service','-p','ExecStartPre','--value'],
                        text=True,timeout=10,stderr=log)
    commands=re.findall(r'\bpath=([^ ;}]+)',raw)
    names=[Path(x).name for x in commands]
    allowed={'bash','sh','test','sleep','mkdir','install','python','python3','env','timeout','flock','systemctl'}
    names=[n if n in allowed else 'other' for n in names]
    hints=[n for n in ('trinity_deploy.py','trinity_fast.py','source/SectorRS','/var/www','trinity_continuation') if n in raw]
    return ('review '+','.join(names or ['command'])+' '+' '.join(hints)) if raw.strip() else 'none'


def nginx_test():
    # Check the included location against a throwaway server configuration.
    nginx = shutil.which('nginx') or '/usr/sbin/nginx'
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        folder=Path(tmp)
        snippet=(app/'ops/v2-ledger.nginx.conf').read_text()
        conf='''error_log stderr;
pid qa.pid;
events {}
http {
 access_log off;
 client_body_temp_path body;
 proxy_temp_path proxy;
 fastcgi_temp_path fastcgi;
 scgi_temp_path scgi;
 uwsgi_temp_path uwsgi;
 server {
  listen 127.0.0.1:18976;
  auth_basic "QA";
  auth_basic_user_file qa.users;
'''+snippet+'\n }\n}\n'
        (folder/'qa.conf').write_text(conf)
        sp.run([nginx,'-t','-e','stderr','-p',tmp+'/','-c',str(folder/'qa.conf')],
               check=True,timeout=20,stdout=log,stderr=log)
    return 'PASS isolated Nginx syntax only'


def browser_setup():
    need(shutil.disk_usage(dest).free>4*1024**3,'less than 4 GiB free')
    env['PLAYWRIGHT_BROWSERS_PATH']=str(dest/'browsers')
    env['PIP_NO_INPUT']='1'
    env['PIP_DISABLE_PIP_VERSION_CHECK']='1'
    uv=shutil.which('uv') or str(Path.home()/'.local/bin/uv')
    if Path(uv).is_file():
        call([uv,'venv','--python',sys.executable,str(dest/'venv')],90)
        call([uv,'pip','install','--python',str(py),'playwright==1.56.0'],240)
    else:
        call([sys.executable,'-m','venv',str(dest/'venv')],90)
        call([py,'-m','pip','install','playwright==1.56.0'],240)
    return 'PASS private QA environment'


def call(args,timeout):
    return sp.run(args,stdout=log,stderr=sp.STDOUT,env=env,timeout=timeout,check=True)


def browser(engine):
    test=review_dir/'ops/test_v2_browser.py'
    need(digest(test)==BROWSER,'browser test checksum')
    args=[py,'-m','playwright','install']
    if engine=='chromium':
        args.append('--only-shell')
    try:
        call(args+[engine],480)
    except sp.CalledProcessError:
        raise Check('browser download or system libraries')
    result=dest/(engine+'.log')
    with result.open('w') as out:
        rc=sp.call([py,'-Bu',test,site,'--engine',engine],stdout=out,stderr=sp.STDOUT,env=env,timeout=480)
    raw=result.read_text(errors='replace')
    if rc:
        missing=sorted(set(re.findall(r'lib[\w.+-]+\.so(?:\.\d+)*',raw)))
        if missing:
            raise Check('missing libraries '+', '.join(missing[:6]))
        if 'Browser validation failed' in raw:
            failed=[json.loads(s) for s in raw.splitlines() if s.startswith('{"width"')]
            if failed:
                record=failed[-1]
                pages=[f[2] for f in record['faults'] if isinstance(f,list) and re.fullmatch('[a-z]+',f[2])]
                raise Check(str(record['width'])+'px '+(', '.join(dict.fromkeys(pages)) or 'page error'))
        raise Check('timeout' if 'Timeout' in raw else 'browser launch or page error')
    return 'PASS 21 routes x 4 cycles x 4 sizes'


def attempt(name,fn):
    print('Checking '+name,flush=True)
    try:
        status=fn()
    except Exception as err:
        traceback.print_exc(file=log)
        status='CHECK '+(str(err) if isinstance(err,Check) else type(err).__name__)
    summary.append(name+' | '+status)
    return not status.startswith('CHECK')


def exercise_ledger():
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        return account_test(Path(tmp))


def unchanged():
    need(CURRENT.resolve(strict=True)==before and digest(CURRENT/'rs_leadership.html')==before_sha,
         'live target or HTML changed during check')
    return 'PASS target and dashboard unchanged'


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--pc':
        p=panel(Path(sys.argv[2]))
        print(rank_check(p))
        print('Rank SHA256',fingerprint(p))
        sys.exit(0)
    if len(sys.argv)!=2 or os.geteuid()==0:
        sys.exit('Use the Trinity user and the previous review path')
    os.umask(0o077)
    review_dir=Path(sys.argv[1]).absolute()
    dest=Path(tempfile.mkdtemp(dir=BASE,prefix='stage-qa-'))
    print('Private QA directory',dest,flush=True)
    os.chdir(dest)
    py=dest/'venv/bin/python'
    env={k:v for k,v in os.environ.items() if k in ('PATH','HOME','LANG','LC_ALL','USER','TZ')}
    summary=[]
    with (dest/'qa.log').open('w',buffering=1) as log:
        try:
            before=CURRENT.resolve(strict=True)
            before_sha=digest(CURRENT/'rs_leadership.html')
            attempt('Refresh pre-start',prestart)
            app,site,p=review()
            summary.append('Staged data | PASS hashes match original run')
            sys.path.insert(0,str(app))
            attempt('Rank tiers',lambda:rank_check(p))
            attempt('Weights',lambda:weights(app,p))
            attempt('Portfolio',exercise_ledger)
            attempt('Proxy',nginx_test)
            if attempt('Browser tools',browser_setup):
                for engine in ('chromium','webkit'):
                    attempt(engine,lambda:browser(engine))
            attempt('Live site',unchanged)
        except Exception as err:
            traceback.print_exc(file=log)
            summary.append('Stopped | '+(str(err) if isinstance(err,Check) else type(err).__name__))
    summary.append('NO ACTIVATION | '+dest.name)
    (dest/'summary.txt').write_text('\n'.join(summary)+'\n')
    print('===== SHARE SUMMARY ONLY =====',*summary,sep='\n')
