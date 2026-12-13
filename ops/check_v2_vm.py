"""Run once as the Trinity service user with .venv311/bin/python -IB.
Only stage. Never activate, change system packages, restart units or send alerts.
"""
import ast
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sqlite3
import subprocess as sp
import sys
import tarfile
import tempfile
import socket
import traceback
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

REV = '0670ae04d21df3828d771d88d2f889249dec7b96'
BASE = Path.home() / 'Trinity'
OPS = BASE / 'operations'
V2 = BASE / 'v2'
WEB = Path('/var/www/trinity-live')
LIVE = WEB / 'current'
PY = BASE / '.venv311/bin/python'
IST = timezone(timedelta(hours=5, minutes=30))
# Test dependencies are pinned separately from the release manifest.
EXTRA = {
    "ops/test_v2_offline.sh": "5c3258365b2143bcb21d089f1600e8a743efa0d620215ef11ae34e8c85bd97d6",
    "test_trinity_v2.py": "e314fd44bf22778f4b4054bd38c23095163ad04e3b804a65e80190111a6363d6",
    "test_trinity_free_quotes.py": "d7a6bbef105acf828d8ab197b6b07337f2d890da1372a2ae9d79265d57c254d8",
    "test_trinity_navigation.py": "f0e443bb92e4a5fefcbdeab18b135fcc5ee8610095791124ea3bb0df90e80e8b",
    "test_trinity_release.py": "791dfdb8193b7b8473e89ea246172ce9243f1eaf82525e67fb794f54b819d792",
    "test_v2_telegram.py": "429d8eb489942897728647337d1aed13a630e522e900ff55296bd3cb4793294f",
    "test_trinity_ledger.py": "fca495cd3acbf28afc990c0f315ad7efcd528c37f1109d1a5022067c70de0a44",
    "strategy_g_layout.test.js": "8ef90659a63a9f77f4908128d9725b9e61cc59d63d82a45ca9bc808f13e711d6",
    "strategy_g_panel.test.js": "09aadce7eef3332f05cab0f74b3b01173cc219cbacdec18893919bd0c68844df",
    "trinity_actual_portfolio.test.js": "939ed4968e5b9664a2c542306a8369f5b4513162fc177c0a4a535b441c09fb76",
    "trinity_ema_monitor.test.js": "513a4b513693711b3a25b75d412fdf95843d1770d335acbca3de9793c4378580",
    "trinity_performance.test.js": "96297f6d75452d69ee5c877a1cde8ccda8f04b288302308cff626663f72ecd28",
    "trinity_top_bar_layout.test.js": "f0c13c586a81bcbaace86e7a37eed91282754274b6af1ec90b09eb7c2e16eab4",
    "test_trinity_replay.js": "53d1cb57df141d2e460377cf58b510051b105e7592e4e2208b00ddb3a8ddc023",
    "test_trinity_status.js": "6ed828038fd3f1e22289a28fdca0d15435f328bd475875f371c7cb74971a3b87",
    "test_trinity_v2_signal.js": "4edfa26380daf510f433c5c966cf4d476414295c9f0c73ebab09ff28246880bc",
    "test_v2_integration.js": "dad63ae77e569eec1a49f3e5447cb574417d6ef6a9e9c25e0f7eebc3da267528",
    "test_v2_routes.js": "ca1f3a9e294bec9883a3fd33cc428be5449d0cd1a7d1c4494eac4e3e21375ac8",
    "strategy_g_panel.js": "163cd0655c3fe2529f7364cb156aedb8a8ae1d3b4b772b77158544b73201319d",
    "trinity_actual_portfolio.js": "d601cd6e8ce61ee065e61c2ba4e564128a811f742ab6408437efa4c34e876578",
    "trinity_ema_monitor.js": "13fffe3b85727fc732b87ab7eabdfb44ab85cde81b2744e68ef52c5b57cd6523",
    "trinity_performance.js": "3df160c8e67b69ec070cdbfbb5e58b4cfc2591b6b410c2846fabd7cdb7748f1c",
    "ops/v2-release.json": "c660a21debc6d9d89b2beeef6a91f148ef130df8d1edc5d66ea0e36b9f14bb32",
    "ops/test_v2_browser.py": "7cd075a40a3f3db11655c62fd11ddff30a7718317afe6d0e16f65cf567b8a29d"
}
class Stop(Exception):
    """Only fixed diagnostics or non-sensitive codes may be shared."""


def require(value, message):
    if not value:
        raise Stop(message)


def report(line):
    print(line, flush=True)
    with (work/'summary.txt').open('a') as out:
        print(line, file=out)


def attempt(label, function):
    print('Checking', label, '...', flush=True)
    try:
        result = function()
        report(label+' | '+str(result))
        return True
    except Exception as error:
        traceback.print_exc(file=log)
        detail = str(error) if isinstance(error, Stop) else type(error).__name__
        if isinstance(error, OSError) and error.errno:
            detail += ' errno '+str(error.errno)
        if isinstance(error, sp.CalledProcessError):
            detail += ' exit '+str(error.returncode)
        report(label+' | CHECK '+detail)
        return False


def run(*cmd, timeout=45):
    return sp.check_output(cmd, stderr=log, text=True, timeout=timeout).strip()


def get(url, dest):
    run('curl','-q','-fsSL','--proto','=https','--proto-redir','=https',
        '--retry','2','--connect-timeout','12','--max-time','180','-o',dest,url,timeout=600)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def checkout():
    # Reuse only bytes matching pinned digests. Never execute an old stage.sh.
    cache = [p for p in BASE.glob('stage-check.*') if p.is_dir() and not p.is_symlink()]
    def copy(name, digest):
        dest = work/name
        dest.parent.mkdir(exist_ok=True)
        for folder in cache:
            p = folder/name
            if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(folder) and sha(p)==digest:
                shutil.copyfile(p,dest)
                break
        else:
            try:
                get('https://raw.githubusercontent.com/darvasboys-lab/Sector-RS-Dashboard/'+REV+'/'+name,dest)
            except sp.SubprocessError as err:
                raise Stop('download '+name) from err
        require(sha(dest)==digest, 'SHA256 '+name)
    for item in EXTRA.items():
        copy(*item)
    files = json.loads((work/'ops/v2-release.json').read_text())['files']
    for item in files.items():
        copy(*item)
    return f'PASS {len(files)} release files + {len(EXTRA)} test/manifest files'


def node_version(binary):
    if binary:
        try:
            v = run(binary,'-p','process.versions.node',timeout=8)
            if re.fullmatch(r'\d+\.\d+\.\d+',v) and int(v.split('.')[0])>=18:
                return v
        except (OSError,sp.SubprocessError):
            pass


def node():
    service = shutil.which('node', path='/usr/local/bin:/usr/bin:/bin')
    version = node_version(service)
    if version:
        os.environ['PATH'] = str(Path(service).parent)+':'+os.environ['PATH']
        return 'PASS '+version+' on standard path'
    for path in (shutil.which('node'),shutil.which('nodejs')):
        version = node_version(path)
        if version:
            (work/'node').symlink_to(Path(path).resolve())
            break
    if not version:
        arch = {'x86_64':'x64','aarch64':'arm64'}.get(platform.machine())
        require(arch and platform.system()=='Linux','unsupported private Node platform')
        base = 'https://nodejs.org/dist/latest-v22.x/'
        sums = work/'SHASUMS256.txt'
        archive = work/'node.tar.xz'
        get(base+sums.name,sums)
        match = re.search(r'^([0-9a-f]{64})\s+(node-v22\.\d+\.\d+-linux-'+arch+r'\.tar\.xz)$',sums.read_text(),re.M)
        require(match,'Node checksum list')
        get(base+match[2],archive)
        require(sha(archive)==match[1],'Node checksum')
        with tarfile.open(archive,'r:xz') as tar:
            member = tar.getmember(match[2].removesuffix('.tar.xz')+'/bin/node')
            require(member.isfile() and member.size<300*2**20,'Node archive')
            with tar.extractfile(member) as src, (work/'node').open('xb') as dst:
                shutil.copyfileobj(src,dst)
        (work/'node').chmod(0o700)
        archive.unlink()
    os.environ['PATH'] = str(work)+':'+os.environ['PATH']
    version = node_version(work/'node')
    require(version,'Node 18+ unavailable')
    return 'PASS '+version+' staging only | service Node pending'


def dependencies():
    missing = []
    for module in ('requests','cryptography','numpy','pandas','yfinance'):
        if sp.call([PY,'-B','-c','import '+module],stdout=log,stderr=log,timeout=60):
            missing.append(module)
    require(not missing,'imports '+','.join(missing))
    return 'PASS Python '+platform.python_version()+' and imports'


def units():
    status = []
    for name in ('quotes','telegram','refresh'):
        unit = 'trinity-'+name+'.service'
        keys = 'User ActiveState ExecStartPre ExecStartPost ProtectHome ProtectSystem ReadWritePaths DropInPaths OnSuccess OnFailure TriggeredBy'
        raw = run('systemctl','show',unit,'--no-pager',*['--property='+k for k in keys.split()])
        p = dict(row.split('=',1) for row in raw.splitlines() if '=' in row)
        flags = [k for k in ('ExecStartPre','ExecStartPost','DropInPaths','ReadWritePaths') if p.get(k)]
        if p.get('User')!=run('id','-un'):
            flags.append('user mismatch')
        for k in ('ProtectHome','ProtectSystem'):
            if p.get(k,'no') not in ('no','false'):
                flags.append(k)
        if name=='refresh':
            flags += [k for k in ('OnSuccess','OnFailure') if p.get(k)]
            if 'trinity-refresh.timer' not in p.get('TriggeredBy',''):
                flags.append('timer?')
        status.append(name+' '+p.get('ActiveState','?')+(' ['+','.join(flags)+']' if flags else ''))
    timer = run('systemctl','show','trinity-refresh.timer','-p','NextElapseUSecRealtime','--value')
    try:
        timer = datetime.fromtimestamp(int(run('date','-d',timer,'+%s')),IST).strftime('%d %b %H:%M IST') if timer else 'unset'
    except sp.SubprocessError:
        timer='check time'
    return ', '.join(status)+' | next '+timer


def quote_listener():
    with socket.create_connection(('127.0.0.1',8765),timeout=4):
        return 'PASS local port 8765 | live prices untested'


def backup():
    pairs = sorted((p for p in (BASE/'checkpoints').glob('*/application.tar.gz')
                    if p.is_file() and not p.is_symlink()),key=lambda f:f.stat().st_mtime,reverse=True)
    require(pairs,'no application checkpoint')
    for archive in (pairs[0],pairs[0].with_name('private-config.tar.gz')):
        require(archive.is_file() and not archive.is_symlink() and archive.stat().st_size,'checkpoint pair incomplete')
        # Read through end of stream to check gzip CRC. No extraction or member output.
        run('gzip','-t','--',archive,timeout=600)
        with tarfile.open(archive,'r|gz') as tar:
            require(any(m.isfile() and m.size for m in tar),'empty tar')
            for _ in tar:
                pass
    return 'PASS newest pair readable '+datetime.fromtimestamp(pairs[0].stat().st_mtime,IST).strftime('%d %b %H:%M IST')+' | no restore'


def secure(path):
    return (path.is_file() and not path.is_symlink() and path.stat().st_uid==os.getuid()
            and not path.stat().st_mode & 0o077 and path.stat().st_size>0)


def account():
    if V2.is_symlink():
        raise Stop('linked directory')
    if not V2.exists():
        return 'pending owner, key, owner.netrc'
    require(not V2.is_symlink() and not V2.stat().st_mode & 0o077,'private directory permissions')
    pending = [n for n in ('owner','account.key','owner.netrc') if not secure(V2/n)]
    if 'account.key' not in pending and (V2/'account.key').stat().st_size!=32:
        pending.append('key length')
    return 'missing or check permissions '+', '.join(pending) if pending else 'files present | sign-in untested'


def telegram():
    p = OPS/'telegram/bot.env'
    require(secure(p),'bot.env missing or permissions')
    keys = dict(line.strip().split('=',1) for line in p.read_text().splitlines() if '=' in line and not line.startswith('#'))
    require(all(keys.get(key,'').strip() for key in ('TRINITY_TELEGRAM_TOKEN','TRINITY_TELEGRAM_CHAT_ID')),'bot settings incomplete')
    state = V2/'trinity-v2.sqlite3'
    paired = False
    if not V2.is_symlink() and secure(state):
        with sqlite3.connect(state.as_uri()+'?mode=ro&immutable=1',uri=True) as db:
            row = db.execute("SELECT v FROM kv WHERE k='group'").fetchone()
            paired = bool(row and json.loads(row[0]))
    return 'settings present | V2 group '+('stored' if paired else 'unconfirmed')+' | no send'


def nginx():
    cfg = run('sudo','-n','nginx','-T',timeout=15)
    present = re.search(r'proxy_set_header\s+X-Trinity-Owner\s+\$remote_user\s*;',cfg)
    return 'syntax OK | ledger route '+('found' if '/api/trinity-v2/ledger' in cfg else 'pending')+' | owner header '+('found' if present else 'pending')


def origin():
    tree = ast.parse((OPS/'trinity_deploy.py').read_text(encoding='utf-8-sig'))
    value = next((n.value.value for n in tree.body if isinstance(n,ast.Assign) and isinstance(n.value,ast.Constant)
                  and any(getattr(t,'id','')=='ORIGIN' for t in n.targets)),None)
    require(isinstance(value,str) and re.fullmatch(r'https://[A-Za-z0-9.-]+(:[0-9]+)?',value),'publisher HTTPS origin')
    require(not V2.is_symlink(),'linked private directory')
    if V2.exists():
        require(V2.is_dir() and V2.stat().st_uid==os.getuid() and not V2.stat().st_mode&0o077,'private directory permissions')
    p = V2/'origin'
    require(not p.is_symlink() and (not p.exists() or p.read_text().strip()==value),'origin mismatch')
    return value


def https():
    url = origin()
    host = urlsplit(url)
    codes = []
    for path in ('/','/api/free-quotes','/api/trinity-v2/ledger'):
        try:
            code = run('curl','-q','-sS','--noproxy','*','--max-time','10','--resolve',
                       f'{host.hostname}:{host.port or 443}:127.0.0.1','-o','/dev/null','-w','%{http_code}',url+path)
        except sp.SubprocessError:
            code='TLS/error'
        codes.append(code)
    return 'site/quotes/ledger '+'/'.join(codes)+' (expect 401 each)'


def offline():
    path = work/'tests.log'
    with path.open('w') as out:
        rc = sp.call(['bash','ops/test_v2_offline.sh'],env=dict(os.environ,PYTHON=str(PY)),
                     stdout=out,stderr=sp.STDOUT,timeout=900)
    result = path.read_text(errors='replace')
    count = re.search(r'Ran (\d+) tests',result)
    success = rc==0 and count and 'Inline scripts parsed' in result
    if not success:
        tests = re.findall(r'^(?:ERROR|FAIL): (test_\w+)',result,re.M)
        faults = re.findall(r'^(\w+(?:Error|Exception)):',result,re.M)
        suite = re.findall(r'([\w.]+(?:test\.js|\.py)):\d+',result)
        raise Stop('exit '+str(rc)+' '+' '.join(dict.fromkeys((tests[:3]+faults[-2:]+suite[-1:]))))
    return 'PASS '+count[1]+' Python + 11 JS suites + inline scripts'


def read_status():
    p = LIVE/'dashboard_update_status.js'
    data = json.loads(p.read_text(encoding='utf-8-sig').split('=',1)[1].strip().rstrip(';'))
    day = data.get('target')
    require(isinstance(day,str) and re.fullmatch(r'\d{4}-\d\d-\d\d',day),'unknown live date')
    return day+' | '+('CURRENT' if data.get('state')=='CURRENT' else 'check freshness')+' | '+('V2' if (LIVE/'trinity_v2_panel_data.js').exists() else 'legacy')


def audit():
    markers = release.continuation(OPS,LIVE)
    hooks = run('systemctl','show','trinity-refresh.service','-p','OnSuccess','-p','OnFailure','-p','TriggeredBy')
    issues = [k for k,v in markers.items() if v]
    if 'continuation' in hooks.lower() or not re.search('^OnSuccess=$',hooks,re.M):
        issues.append('refresh hooks')
    require(not issues,', '.join(issues))
    return 'PASS no listed continuation markers or success hooks'


def resources():
    free = shutil.disk_usage(BASE).free
    ram = int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])//1024
    src = (V2/'current').resolve()/'app' if (V2/'current').is_symlink() else BASE/'source/SectorRS'
    require(src.is_dir() and src.resolve().is_relative_to(BASE.resolve()),'application source')
    size = sum(p.stat().st_size for p in src.rglob('*') if p.is_file() and not p.is_symlink())
    need = 2*size+2**30
    report(f'Space MiB | disk {free>>20} need >{need>>20}, RAM {ram}, web {shutil.disk_usage(WEB).free>>20}')
    require(free>need and ram>=100 and os.access(WEB,os.W_OK|os.X_OK),'space or web permissions')
    missing = [p for p in ('smart_shortlist.py','eligible_breadth.py','recommendation_journal.py',
                           'yahoo_refresh.py','build_rs_rank.py','stock_eligibility.py','prices_hlc.pkl','sectors.csv')
               if not (src/p).is_file()]
    require(not missing,'source '+','.join(missing))
    return 'PASS required inputs present'


def stage():
    global slot, site
    value = origin()
    V2.mkdir(exist_ok=True,mode=0o700)
    if not (V2/'origin').exists():
        with (V2/'origin').open('x') as f:
            print(value,file=f)
    os.environ['TRINITY_CALENDAR_DIR'] = str(V2/'calendar')
    path = work/'stage.log'
    with path.open('w') as out:
        # The release CLI locks, re-audits, copies the application and builds only a candidate.
        rc = sp.call([PY,'-Bu','ops/trinity_v2_release.py','stage'],stdout=out,stderr=sp.STDOUT)
    raw = path.read_text(errors='replace')
    match = re.search(r'^Private staging area (.+)$',raw,re.M)
    if rc or not match:
        clues = ['Review live web layout','Check services and refresh timer','Review Phase 2',
                 'Insufficient free resources','Refresh in progress','Review linked app paths',
                 'Need space','Node 18','No space left','Permission denied','Nifty session probe',
                 'Unknown or duplicate web assets','Vault requires','Missing chart chunk','Code checksum mismatch',
                 'Expected latest completed session','Unexpected template','Unverified dashboard','Invalid V2 feed',
                 'V2 history mismatch','V2 vault provenance mismatch','Previously sealed','Stale or invalid price chart',
                 'VAULT ERROR','adjusted-price revision','No module named','STALE','Refresh reviewed NSE']
        causes = [c for c in clues if c.lower() in raw.lower()]
        causes += re.findall(r'^([A-Za-z]+Error):',raw,re.M)[-2:]
        causes += re.findall(r'File "[^"]*/([\w.-]+\.py)", line (\d+)',raw)[-1:]
        raise Stop('exit '+str(rc)+' '+' '.join(x if isinstance(x,str) else ':'.join(x) for x in causes))
    slot = Path(match[1])
    require(slot.parent==V2 and re.fullmatch(r'slot-[a-z0-9_]+',slot.name) and not slot.is_symlink(),'slot path')
    site = release.check_stage(slot)
    return 'PASS '+slot.name+' | staged assets verified'


def rankings():
    import trinity_v2_telegram as bot
    panel = release.load(site,'trinity_v2_panel_data','STRATEGY_G_PANEL_DATA')
    perf = release.load(site,'trinity_v2_performance_data','TRINITY_PERFORMANCE_DATA')
    names = bot.gems(panel)
    rows = [{k:r[k] for k in ('symbol','sector','priority')} for r in panel['ranked']]
    digest = hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    details = dict(date=panel['date'],eligibility=panel.get('eligibilityAsOf'),prelaunch=panel['prelaunch'],
                   ranked=rows,ranking_sha256=digest,watchlist=names,model=perf['rows'][-1] if perf['rows'] else None)
    (work/'compare.json').write_text(json.dumps(details,indent=2,allow_nan=False))
    report('Ranked '+str(len(rows))+' | '+panel['date']+' | prelaunch '+str(panel['prelaunch'])+' | model sessions '+str(len(perf['rows'])))
    report('Rank SHA256 '+digest)
    scores = {r['symbol']:float(r['priority']) for r in rows}
    return ', '.join(s+' '+str(scores[s]) for s in names) or 'empty'


def browser(engine):
    if sp.call([PY,'-B','-c','import playwright.sync_api'],stdout=log,stderr=log):
        return 'pending | Playwright unavailable'
    with (work/(engine+'.log')).open('w') as out:
        rc = sp.call([PY,'-B','ops/test_v2_browser.py',site,'--engine',engine],
                     stdout=out,stderr=sp.STDOUT,timeout=360)
    require(rc==0,'browser unavailable or layout errors')
    return 'PASS 360/390/430/1440'


def unchanged():
    require(before is not None and LIVE.resolve(strict=True)==before,'live pointer changed or unavailable')
    require(before_hash==sha(LIVE/'rs_leadership.html'),'live HTML changed')
    return 'PASS same live target and HTML'


def main():
    global before,before_hash,release
    report('TM V2 '+REV[:7]+' | '+datetime.now(IST).strftime('%d %b %H:%M IST')+' | '+work.name)
    try:
        before = LIVE.resolve(strict=True)
        before_hash = sha(LIVE/'rs_leadership.html')
    except OSError:
        before = None
    attempt('Live data',read_status)
    attempt('Units',units)
    attempt('Quotes',quote_listener)
    space = attempt('Inputs',resources)
    attempt('Backup',backup)
    attempt('Portfolio',account)
    attempt('Telegram',telegram)
    attempt('Nginx',nginx)
    attempt('HTTPS',https)
    code = attempt('Checksums',checkout)
    python_ok = attempt('Python',dependencies)
    node_ok = attempt('Node',node)
    ok = False
    if code:
        sys.path[:0] = [str(work/'ops'),str(work)]
        import trinity_v2_release as release
        history = attempt('History',audit)
        release_ok = attempt('Release audit',release_audit)
        tests = node_ok and python_ok and attempt('Offline',offline)
        if not node_ok or not python_ok:
            report('Offline | blocked by runtime')
        if history and space and tests and release_ok and before:
            print('Building candidate with market data. This may take time.',flush=True)
            if attempt('Stage',stage):
                ok = attempt('Watchlist',rankings)
                for engine in ('chromium','webkit'):
                    attempt(engine,lambda:browser(engine))
        else:
            report('Stage | blocked by preflight')
    same = attempt('Live site',unchanged)
    return ok and same


def release_audit():
    with (work/'audit.log').open('w') as out:
        rc = sp.call([PY,'-B','ops/trinity_v2_release.py','audit'],stdout=out,stderr=sp.STDOUT)
    if rc:
        raw = (work/'audit.log').read_text(errors='replace')
        reasons = ['Review live web layout','Review Phase 2','Refresh in progress',
                   'Insufficient free resources','Check services and refresh timer','Code checksum mismatch']
        raise Stop(next((r for r in reasons if r in raw),'audit exit '+str(rc)))
    return 'PASS'


if __name__=='__main__':
    os.umask(0o077)
    if os.geteuid()==0 or not BASE.is_dir() or not PY.is_file() or sys.version_info<(3,11):
        raise SystemExit('Use your Trinity SSH user and .venv311/bin/python')
    lock = os.open(BASE,os.O_DIRECTORY|os.O_RDONLY)
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit('Another Trinity VM check is running')
    for key in list(os.environ):
        if key.startswith(('TRINITY_','NODE_','PYTHON')) or key in ('BASH_ENV','ENV'):
            del os.environ[key]
    work = Path(tempfile.mkdtemp(dir=BASE,prefix='review-v2-'))
    os.chdir(work)
    passed = False
    with (work/'private.log').open('a',buffering=1) as log:
        try:
            passed = main()
        except Exception as error:
            traceback.print_exc(file=log)
            report('Check stopped | '+type(error).__name__)
        report(('STAGING PASSED' if passed else 'STAGING INCOMPLETE')+' | NO ACTIVATION')
    print('\n===== SHARE THIS SUMMARY ONLY =====')
    print((work/'summary.txt').read_text(),flush=True)
    sys.exit(0 if passed else 1)
