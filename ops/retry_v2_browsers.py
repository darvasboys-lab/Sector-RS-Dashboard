"""Retry only the browser checks with a disposable, non-root Debian library tree."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile

ROOT=Path.home()/'Trinity'
REVIEW='f315a275b335010001b28f359d286d05d6d6ad38180bf83dddc054bb4dcf314e'
PACKAGES="""libasound2 libatk-bridge2.0-0 libatk1.0-0 libatspi2.0-0 libcairo2 libcairo-gobject2
libcups2 libdbus-1-3 libdrm2 libgbm1 libglib2.0-0 libnspr4 libnss3 libpango-1.0-0
libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0
libxrandr2 libxshmfence1 libx11-xcb1 libgles2 libegl1 libgl1 libgtk-3-0 libgtk-4-1
libgdk-pixbuf-2.0-0 libgraphene-1.0-0 libharfbuzz-icu0 libhyphen0 liblcms2-2
libmanette-0.2-0 libopus0 libpng16-16 libsecret-1-0 libvpx7 libvpx9 libwebp7
libwebpdemux2 libwoff1 libxslt1.1 libxml2 libavif15 libavif16 libjpeg62-turbo
libjpeg-turbo8 libevent-2.1-7 libgstreamer1.0-0 libgstreamer-plugins-base1.0-0
libgstreamer-plugins-bad1.0-0 gstreamer1.0-plugins-base libflite1 libenchant-2-2
libx264-163 libx264-164 libatomic1 libfontconfig1 fonts-liberation fonts-dejavu-core
libnotify4 libwayland-client0 libwayland-egl1 libwayland-server0 libepoxy0
libsoup-3.0-0 libgudev-1.0-0 libopenjp2-7 libjxl0.7 libjxl0.11 libgles2""".split()


def packages(available):
    result=set()
    for name in PACKAGES:
        for n in (name+'t64',name):
            if n in available:
                result.add(n)
                break
    return sorted(result)


def libs(tmp,env):
    names=packages(set(sp.check_output(['apt-cache','pkgnames'],text=True,stderr=log).splitlines()))
    if not names:
        return 'no local APT index'
    plan=sp.check_output(['apt-get','-s','--no-remove','--no-install-recommends','install',*names],
                         text=True,stderr=log,timeout=90)
    todo=[]
    for line in plan.splitlines():
        m=re.match(r'^Inst ([a-z0-9.+-]+)(?::\S+)? \(([^ ]+)',line)
        if m and m[1].startswith(('lib','fonts-','gstreamer','fontconfig')) and m[1]!='libc6':
            todo.append(m[1]+'='+m[2])
    tree=tmp/'packages'
    tree.mkdir()
    # download has no install step. No maintainer scripts or system configuration.
    for i in range(0,len(todo),35):
        sp.run(['apt-get','-o','Acquire::Retries=1','download',*todo[i:i+35]],
               cwd=tmp,stdout=log,stderr=log,timeout=240,check=False)
    archives=list(tmp.glob('*.deb'))
    for deb in archives:
        sp.run(['dpkg-deb','-x',deb,tree],check=True,stdout=log,stderr=log,timeout=90)
    paths=[p for d in (tree/'usr/lib',tree/'lib') for p in [d,*d.glob('*-linux-gnu*')] if p.is_dir()]
    env.update(LD_LIBRARY_PATH=':'.join(map(str,paths)),XDG_DATA_DIRS=str(tree/'usr/share')+':/usr/local/share:/usr/share',
               XDG_CACHE_HOME=str(tmp/'cache'),XDG_CONFIG_HOME=str(tmp/'config'),
               GSETTINGS_BACKEND='memory',LIBGL_ALWAYS_SOFTWARE='1',WEBKIT_DISABLE_DMABUF_RENDERER='1')
    for p in paths:
        if (p/'gstreamer-1.0').is_dir():
            env['GST_PLUGIN_PATH_1_0']=str(p/'gstreamer-1.0')
    fonts=tmp/'fonts.conf'
    fonts.write_text(f'<fontconfig><dir>{tree}/usr/share/fonts</dir><dir>/usr/share/fonts</dir><cachedir>{tmp}/fc</cachedir></fontconfig>')
    env['FONTCONFIG_FILE']=str(fonts)
    return f'{len(archives)}/{len(todo)} private packages extracted'


def diagnose(raw):
    missing=sorted(set(re.findall(r'lib[\w.+-]+\.so(?:\.\d+)*',raw)))
    if missing:
        return 'libraries '+', '.join(missing[:10])
    for line in raw.splitlines():
        if line.startswith('{"width"'):
            r=json.loads(line)
            if r['faults']:
                faults=[str(x[2]) for x in r['faults'] if isinstance(x,list) and re.fullmatch('[a-z]+',str(x[2]))]
                return str(int(r['width']))+'px '+(','.join(dict.fromkeys(faults)) or 'page JS or network error')
    for clue in ['Missing tab','Timeout','Executable doesn','Host system is missing','Permission denied','SIGSEGV','SIGTRAP','sandbox','TargetClosedError','ImportError','Browser closed']:
        if clue.lower() in raw.lower():
            return clue
    return 'launch or page error'


def prestart():
    raw=sp.check_output(['systemctl','show','trinity-refresh.service','-p','ExecStartPre','--value'],text=True,timeout=10)
    commands=[Path(c).name for c in re.findall(r'\bpath=([^ ;}]+)',raw)]
    args=re.findall(r'argv\[\]=([^;]+)',raw)
    safe={'sleep','test','true','mkdir','install','systemctl','flock','env','bash','sh','rm','chown','chmod','touch','date','logger','timeout','find','cp','python3','python','mountpoint','systemd-tmpfiles','systemd-run','nice','ionice','curl','wget','printf','echo','sync','cat','df','ln','unlink','truncate','mv','systemd-notify','check','timedatectl','systemd-cat','stat','systemd-inhibit','systemd-escape','systemd-ask-password'}
    names=[n if n in safe else 'unclassified' for n in commands]
    flags=[s for s in ('Trinity','/var/www','source/SectorRS','trinity_deploy.py','trinity_continuation','trinity_fast.py','/tmp/','/run/','/var/log','/usr/bin','/usr/local') if s in raw]
    return ','.join(names or ['none detected'])+' | '+','.join(flags)+' | args '+str(len(args))


def run():
    previous=Path(sys.argv[1]).resolve()
    qa=Path(sys.argv[2]).resolve()
    source=previous/'review.py'
    if previous.parent!=ROOT or qa.parent!=ROOT or hashlib.sha256(source.read_bytes()).hexdigest()!=REVIEW:
        raise ValueError('wrong review')
    spec=importlib.util.spec_from_file_location('review',source)
    q=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(q)
    q.review_dir=Path(sys.argv[3]).absolute()
    before=q.CURRENT.resolve(strict=True)
    original=q.digest(q.CURRENT/'rs_leadership.html')
    app,site,p=q.review()
    test=q.review_dir/'ops/test_v2_browser.py'
    if q.digest(test)!=q.BROWSER:
        raise ValueError('test checksum')
    try:
        report.append('Refresh pre-start | '+prestart())
    except Exception:
        report.append('Refresh pre-start | needs local review')
    env={k:v for k,v in os.environ.items() if k in ('HOME','USER','PATH','LANG','TZ','LC_ALL')}
    env['PLAYWRIGHT_BROWSERS_PATH']=str(qa/'browsers')
    if shutil.disk_usage(dest).free<3*1024**3:
        raise RuntimeError('insufficient space')
    with tempfile.TemporaryDirectory(dir=dest) as d:
        print('Preparing private browser libraries',flush=True)
        try:
            report.append('Libraries | '+libs(Path(d),env))
        except Exception as err:
            traceback.print_exc(file=log)
            report.append('Libraries | '+type(err).__name__)
        for browser in ('chromium','webkit'):
            print('Testing '+browser,flush=True)
            try:
                with (dest/(browser+'.log')).open('w') as out:
                    rc=sp.call([qa/'venv/bin/python','-IBu',test,site,'--engine',browser],env=env,
                               stdout=out,stderr=sp.STDOUT,timeout=420)
                raw=(dest/(browser+'.log')).read_text(errors='replace')
                status='PASS 21 routes x 4 sizes x 4 cycles' if not rc else 'CHECK '+diagnose(raw)
            except Exception as err:
                traceback.print_exc(file=log)
                status='CHECK '+type(err).__name__
            report.append(browser+' | '+status)
    same=q.CURRENT.resolve()==before and q.digest(q.CURRENT/'rs_leadership.html')==original
    report.append('Live site | '+('unchanged' if same else 'CHECK changed'))


if __name__=='__main__':
    if os.geteuid()==0 or len(sys.argv)!=4:
        sys.exit('Use your Trinity user and three prior directories')
    os.umask(0o077)
    dest=Path(tempfile.mkdtemp(dir=ROOT,prefix='browser-review-'))
    report=[]
    with (dest/'private.log').open('w') as log:
        try:
            run()
        except Exception as err:
            traceback.print_exc(file=log)
            report.append('Stopped | '+type(err).__name__)
    print('===== SUMMARY =====',*report,'No activation | '+dest.name,sep='\n')
