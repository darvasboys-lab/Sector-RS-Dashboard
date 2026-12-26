"""Staged V2 deployment for the existing Trinity VM. Audit is read-only.
Never publishes research, source trees, private account records, or credentials.
"""
import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
sys.path.insert(0,str(SRC))
from trinity_sessions import previous, session_day
from trinity_fast import pack

BASE=Path.home()/"Trinity"
OPS=BASE/"operations"
WEB=Path("/var/www/trinity-live")
LIVE=WEB/"current"
OLD=BASE/"source/SectorRS"
V2=BASE/"v2"
ACTIVE=V2/"current"
PY=BASE/".venv311/bin/python"
IST=timezone(timedelta(hours=5,minutes=30))
STRATEGY="trinity-v2-rs40-ema30-075"
SERVICES=("trinity-quotes","trinity-telegram","trinity-refresh")
PRICE_BACKUP_GLOB="prices_hlc.pkl.backup_*"
SLOT_COPY_IGNORE=(".git","__pycache__",PRICE_BACKUP_GLOB)
MANIFEST="ops/v2-release.json"
ASSETS=set("""strategy_g_glass.css trinity_performance.css trinity_v2_gold.css trinity_navigation.css
trinity_status.js trinity_v2_ledger.js trinity_navigation.js rs_leadership_data.js eligibility_data.js
stock_eligibility.js eligible_breadth_data.js eligible_breadth.js market_index_data.js market_index_charts.js
price_chart_index.js price_chart.js rsi_mini_chart.js dashboard_update_status.js trinity_v2_panel_data.js
trinity_v2_performance_data.js trinity_v2_performance.js trinity_v2_actual_portfolio.js trinity_v2_signal.js
trinity_v2_strategy_g_panel.js trinity_v2_fresh_recommendations.js trinity_market_header.js
trinity_v2_ema_monitor.js trinity_v2_free_quotes.js strategy_g_layout.js trinity_top_bar_layout.js
trinity-app.webmanifest trinity-icon-192.png trinity-icon-512.png trinity_mid_history_data.js""".split())


def check(ok,msg):
    if not ok:
        raise RuntimeError(msg)


def run(*cmd,cwd=None):
    return subprocess.check_output([str(x) for x in cmd],cwd=cwd,text=True,timeout=45).strip()


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def files(root):
    return {str(p.relative_to(root)):sha(p) for p in sorted(root.rglob("*")) if p.is_file()}


def verify_code(src):
    obj=json.loads((src/MANIFEST).read_text())
    for name,digest in obj["files"].items():
        p=src/name
        check(p.resolve().is_relative_to(src.resolve()) and not p.is_symlink() and sha(p)==digest,"Code checksum mismatch: "+name)
    return obj["files"]


def load(app,name,identifier):
    path=app/(name+".js")
    check(not path.is_symlink(),"Unexpected linked feed")
    raw=path.read_text(encoding="utf-8-sig").strip()
    match=re.fullmatch(r"window\."+re.escape(identifier)+r"\s*=\s*(.*?)\s*;?",raw,re.S)
    check(match,"Invalid assignment "+name)
    return json.loads(match[1])


def verify_feed(app,now=None):
    status=load(app,"dashboard_update_status","DASHBOARD_UPDATE_STATUS")
    panel=load(app,"trinity_v2_panel_data","STRATEGY_G_PANEL_DATA")
    perf=load(app,"trinity_v2_performance_data","TRINITY_PERFORMANCE_DATA")
    day=status.get("target")
    check(day and day==panel.get("date")==perf.get("target") and status.get("state")=="CURRENT"
          and status.get("vault")=="VERIFIED","Unverified dashboard or vault")
    check(panel.get("strategy")==STRATEGY and panel.get("version")==1 and panel.get("verified") is True and
          not any(panel.get(k) for k in ("retained","refreshIssue","preview"))
          and set(panel.get("quarantinedSymbols") or [])==set(panel.get("adjustedSymbols") or [])
          and not set(panel.get("adjustedSymbols") or []) & {r["symbol"] for r in panel.get("ranked",[])},"Invalid V2 feed")
    check(panel.get("prelaunch") is (day<"2026-12-14"),"Launch status mismatch")
    rows=perf.get("rows",[])
    if panel["prelaunch"]:
        check(not rows and not perf.get("complete"),"Unexpected prelaunch investments")
    else:
        dates=[r[0] for r in rows]
        check(perf.get("complete") is True and dates and dates==sorted(set(dates))==panel.get("sessions")
              and dates[-1]==day==perf.get("date") and dates[0]>="2026-12-14","V2 history mismatch")
    if now is not None:
        today=now.date()
        expected=str(today) if session_day(today) and (now.hour,now.minute)>=(15,45) else previous(today)
        check(expected==day,"Expected latest completed session "+expected)
    return day


def two_user_mode():
    import trinity_auth
    return trinity_auth.enabled()


# Only compiled frontend source is eligible for long-lived browser caching.
# Market feeds, HTML, login, account state and all APIs stay outside this namespace.
UI_ASSETS=frozenset(n for n in ASSETS if not n.endswith("_data.js") and n not in
                    {"price_chart_index.js","dashboard_update_status.js","trinity-app.webmanifest","trinity-icon-192.png","trinity-icon-512.png"})


def version_ui_assets(dest):
    page=dest/"rs_leadership.html"
    html=page.read_text()
    for name in sorted(UI_ASSETS):
        source=dest/name
        check(source.is_file() and not source.is_symlink(),"Invalid UI asset")
        digest=sha(source)
        target=dest/"_ui"/digest/name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source,target)
        pattern=r'((?:src|href)=")'+re.escape(name)+r'(?:\?[^"]*)?"'
        html,count=re.subn(pattern,lambda m:m[1]+"/_ui/"+digest+"/"+name+'"',html)
        check(count==1,"Missing UI asset tag "+name)
    page.write_text(html)


def build_site(app,dest,origin,now=None):
    check(re.fullmatch(r'https://[a-zA-Z0-9.-]+(:[0-9]+)?',origin),"HTTPS origin required")
    check(not any(dest.iterdir()),"New empty web release required")
    day=verify_feed(app,now)
    from trinity_mid_history import previous, SYMBOL, NAME
    history=load(app,"trinity_mid_history_data","TRINITY_MID_HISTORY")
    check(history.get("version")==1 and history.get("symbol")==SYMBOL and history.get("name")==NAME
          and history.get("target")==day and len(previous(history,day))==len(history.get("rows",[])),
          "Invalid MidSmall comparison feed")
    html=(app/"rs_leadership.html").read_text(encoding="utf-8-sig")
    tags=re.findall(r'<(?:script|link)\b[^>]*?\b(?:src|href)="([^"]+)"',html)
    names=[urlsplit(tag).path for tag in tags]
    check(set(names)==ASSETS and len(names)==len(ASSETS) and all(not urlsplit(t).netloc and not urlsplit(t).scheme for t in tags),
          "Unknown or duplicate web assets")
    check(html.count("</head>")==1 and 'id="tmCagr"' not in html,"Unexpected template")
    html=html.replace("</head>",'<meta name="trinity-account" content="server-v2">\n</head>')
    if two_user_mode():
        login=app/"trinity_login.html"
        check(login.is_file() and not login.is_symlink(),"Missing login page")
        shutil.copyfile(login,dest/login.name)
        html=html.replace('content="server-v2"','content="server-v2-auth"')
    for name in sorted(ASSETS|{"trinity_momentum_v2.html"}):
        src=app/name
        check(src.is_file() and not src.is_symlink() and src.stat().st_size,"Missing or linked asset "+name)
        if name!="rs_leadership_data.js":
            shutil.copyfile(src,dest/name)
    (dest/"rs_leadership.html").write_text(html)
    client=dest/"trinity_v2_free_quotes.js"
    raw=client.read_text()
    local='location.origin==="http://127.0.0.1:8765"'
    check(raw.count(local)==1,"Origin guard missing")
    client.write_text(raw.replace(local,'location.origin==='+json.dumps(origin)))
    index=load(app,"price_chart_index","PRICE_CHART_INDEX")
    gen=index["generation"]
    check(re.fullmatch("g[0-9a-f]{32}",gen) and index["symbols"] and index["dates"][-1]==day,
          "Stale or invalid price chart generation")
    cache=app/"price_chart_cache"/gen
    check(not cache.is_symlink() and not cache.parent.is_symlink(),"Unexpected linked cache")
    charts=dest/"price_chart_cache"/gen
    charts.mkdir(parents=True)
    for i in set(index["symbols"].values()):
        check(type(i) is int and i>=0,"Invalid chart index")
        f=cache/(str(i)+".js")
        check(not f.is_symlink() and f.is_file() and f.stat().st_size,"Missing chart chunk")
        shutil.copyfile(f,charts/f.name)
    # Optional compact research cache; never publish the raw price cache or vault.
    from trinity_recommendation_history import publish_cached
    publish_cached(app,dest,day)
    folder=pack(dest,source=app/"rs_leadership_data.js")
    check(day in json.loads((dest/folder/"0.js").read_text().split("=",1)[1].rstrip(";"))["snapshots"],"Missing current RS data")
    if two_user_mode():
        version_ui_assets(dest)
    for p in dest.rglob("*"):
        p.chmod(0o755 if p.is_dir() else 0o644)
    dest.chmod(0o755)
    return day


def switch(link,target):
    check(target.is_dir() and (link.is_symlink() or not link.exists()),"Unsafe link switch")
    with tempfile.TemporaryDirectory(dir=link.parent) as tmp:
        pointer=Path(tmp)/"pointer"
        pointer.symlink_to(target.resolve())
        os.replace(pointer,link)


def continuation(ops,web):
    raw=(ops/"trinity_deploy.py").read_text()
    return {"continuation_files":bool(list(ops.glob("trinity_continuation.py*"))),
            "publisher_hook":bool(re.search(r"trinity_continuation|TRINITY_STRICT_INSTALL",raw)),
            "history_db":(ops/"benchmark-58").exists(),"published_history":(web/"trinity-history.html").exists()}


def service_state(name):
    return subprocess.run(["systemctl","is-active","--quiet",name],timeout=10).returncode==0


def audit():
    verify_code(SRC)
    check(LIVE.is_symlink() and LIVE.resolve(strict=True).parent==WEB,"Review live web layout")
    markers=continuation(OPS,LIVE)
    hooks=run("systemctl","show","trinity-refresh.service","-p","OnSuccess","-p","OnFailure","-p","TriggeredBy")
    print(json.dumps(markers),hooks,sep="\n")
    check(not any(markers.values()) and "continuation" not in hooks.lower() and re.search(r"^OnSuccess=$",hooks,re.M),
          "Review Phase 2 before switching services")
    check(not service_state("trinity-refresh.service"),"Refresh in progress")
    health()


def health():
    free=shutil.disk_usage(BASE).free
    memory=int(re.search(r"MemAvailable:\s+(\d+)",Path("/proc/meminfo").read_text())[1])*1024
    states={n:service_state(n) for n in ("trinity-quotes.service","trinity-telegram.service","trinity-refresh.timer")}
    print("Free MiB",free//2**20,"Available RAM MiB",memory//2**20,states,flush=True)
    check(all(states.values()),"Check services and refresh timer")
    check(memory>=100*2**20 and free>=512*2**20,"Insufficient free resources")


def public_origin():
    origin=(V2/"origin").read_text().strip()
    check(re.fullmatch(r'https://[a-zA-Z0-9.-]+(:[0-9]+)?',origin),"Set the authenticated HTTPS site origin")
    return origin


def config():
    origin=public_origin()
    if two_user_mode():
        from trinity_auth import private
        for name in ("auth","accounts","auth/users.sqlite3"):
            path=V2/name
            check(private(path) and (path.stat().st_mode & 0o777)==(0o600 if name.endswith("sqlite3") else 0o700),
                  "Check private path "+name)
        check(private(OPS/"telegram/bot.env"),"Check Telegram configuration")
        return origin,None
    owner=(V2/"owner").read_text().strip()
    check(re.fullmatch(r'https://[a-zA-Z0-9.-]+(:[0-9]+)?',origin) and re.fullmatch(r"[\w.-]{1,80}",owner,re.ASCII),
          "Set site origin and authenticated owner")
    check(not (V2/"account.key").is_symlink() and (V2/"account.key").stat().st_size==32
          and not (V2/"account.key").stat().st_mode & 0o077,"Invalid ledger key")
    check(not (OPS/"telegram/bot.env").stat().st_mode & 0o077,"Private Telegram configuration required")
    check(not (V2/"owner.netrc").is_symlink() and not (V2/"owner.netrc").stat().st_mode & 0o077,"Owner probe credentials must be private")
    return origin,owner


def probe_args(origin):
    host=urlsplit(origin)
    return ["curl","--silent","--show-error","--max-time","12","--noproxy","*",
            "--resolve",f"{host.hostname}:{host.port or 443}:127.0.0.1"]


def wait_for_auth(origin):
    # A successful nginx reload can return before the new workers accept TLS.
    # Only retry known not-ready statuses; never waive the final security probe.
    args=probe_args(origin)+["--max-time","3","-H","Sec-Fetch-Site: same-origin",
                             "-H","X-Trinity-Action: ledger-v2"]
    for attempt in range(8):
        code=run(*args,"-o","/dev/null","-w","%{http_code}",origin+"/api/trinity-v2/auth/session")
        if code=="200":
            return
        check(code in ("401","502","503","504"),"Unexpected auth readiness HTTP "+code)
        if attempt<7:
            time.sleep(1)
    raise RuntimeError("V2 auth endpoint not ready after nginx reload: HTTP "+code)


def login_response(args,url):
    raw=run(*args,"-w","|TRINITY_HTTP|%{http_code}|%{redirect_url}|END",url)
    body,sep,meta=raw.rpartition("|TRINITY_HTTP|")
    check(bool(sep),"Invalid HTTPS probe response")
    code,redirect,end=meta.split("|",2)
    check(end=="END","Invalid HTTPS probe response")
    return body.strip(),code,redirect


def safe_login_response(body,code,redirect,expected,origin):
    # Allow only the exact staged login document or the stock Nginx redirect
    # body. Status and Location alone do not prove protected bytes were withheld.
    if code in ("200","302") and not redirect and body==expected:
        return True
    if code!="302" or redirect not in (origin+"/login","/login"):
        return False
    if not body:
        return True
    return re.fullmatch(
        r"<html>\n<head><title>302 Found</title></head>\n<body>\n"
        r"<center><h1>302 Found</h1></center>\n"
        r"<hr><center>nginx(?:/[0-9]+(?:\.[0-9]+)*(?: \(Debian\))?)?</center>\n"
        r"</body>\n</html>",body.replace("\r\n","\n")) is not None


def probe(origin,account=False):
    args=probe_args(origin)
    if two_user_mode():
        if not account:
            for path in ("/","/api/free-quotes","/api/trinity-v2/ledger"):
                code=run(*args,"-o","/dev/null","-w","%{http_code}",origin+path)
                check(code in ("401","403","302"),"Check current access controls")
            return
        same=args+["-H","Sec-Fetch-Site: same-origin","-H","X-Trinity-Action: ledger-v2"]
        expected=(LIVE/"trinity_login.html").read_text().strip()
        check("TRINITY MOMENTUM" in expected,"Check staged login page")
        for path in ("/","/trinity_v2_panel_data.js"):
            body,code,redirect=login_response(same,origin+path)
            check(safe_login_response(body,code,redirect,expected,origin),
                  "Check unauthenticated login protection for "+path+" (HTTP "+code+")")
        for path in ("/api/free-quotes","/api/vault/status","/api/vault/update","/api/trinity-v2/ledger"):
            code=run(*same,"-o","/dev/null","-w","%{http_code}",origin+path)
            check(code=="401","Check API protection for "+path)
        check(json.loads(run(*same,"--fail",origin+"/api/trinity-v2/auth/session"))=={"authenticated":False},"Check anonymous session")
        for path in ("/api/trinity-v2/auth/check","/_session"):
            code=run(*same,"-o","/dev/null","-w","%{http_code}",origin+path)
            check(code=="404","Check internal auth endpoint protection for "+path)
        body,code,_=login_response(args,origin+"/login")
        check(code=="200" and body==expected,"Check login")
        check('content="server-v2-auth"' in (LIVE/"rs_leadership.html").read_text(),"Check account mode")
        return
    for path in ("/","/api/free-quotes","/api/trinity-v2/ledger"):
        check(run(*args,"-o","/dev/null","-w","%{http_code}",origin+path)=="401","Check HTTPS protection for "+path)
    auth=args+["--netrc-file",V2/"owner.netrc","--fail"]
    content=run(*auth,origin+"/")
    check('content="server-v2"' in content if account else bool(content),"Check dashboard access")
    if account:
        result=json.loads(run(*auth,"-H","Sec-Fetch-Site: same-origin","-H","X-Trinity-Action: ledger-v2",origin+"/api/trinity-v2/ledger"))
        check(isinstance(result.get("revision"),int),"Private account probe failed")


def verify_seal(app,day):
    # A legacy vault may exist for the last pre-launch session.
    if day<"2026-12-14":
        return
    import zipfile
    archive=app/"trinity_data_vault"/day[:4]/day[5:7]/(day+".zip")
    with zipfile.ZipFile(archive) as z:
        manifest=json.loads(z.read("manifest.json"))
        check(manifest.get("strategy")==STRATEGY and manifest.get("date")==day,"V2 vault provenance mismatch")
        for name,digest in manifest["sha256"].items():
            check(hashlib.sha256(z.read(name)).hexdigest()==digest,"Corrupt vault entry")
        sealed=json.loads(z.read("strategy_panel.json"))
    panel=load(app,"trinity_v2_panel_data","STRATEGY_G_PANEL_DATA")
    check(all(panel.get(k)==sealed.get(k) for k in ("strategy","date","ranked","prices","sessions")),
          "Sealed V2 readings differ")
    records={}
    for date in panel["sessions"]:
        check(re.fullmatch(r"\d{4}-\d{2}-\d{2}",date),"Invalid session")
        record=json.loads((app/"trinity_v2_signals"/(date+".json")).read_text())
        check(record.get("date")==date,"Missing V2 session seal")
        records[date]=record
    quarantined=set(panel.get("quarantinedSymbols") or [])
    if quarantined:
        check(not quarantined & {r["symbol"] for r in panel.get("ranked",[])},
              "Quarantined symbol is ranked today")
        import importlib.util
        spec=importlib.util.spec_from_file_location("_tm_v2_feed",app/"trinity_v2_feed.py")
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        touched=set()
        _,why=mod.replay(records,panel["sessions"],touched=touched)
        check(not why,"Sealed V2 replay incomplete")
        check(not quarantined & touched,"Quarantined symbol was held or pending in sealed V2 model")


def stage(app,origin):
    # History is isolated: a missing/invalid research cache must not block EOD publication.
    try:
        target=verify_feed(app)
        from trinity_recommendation_history import OUTPUT,load_json,valid_doc
        if not valid_doc(load_json(app/OUTPUT),target):
            subprocess.run([PY,"-B",app/"trinity_recommendation_history.py","--target",target],cwd=app,timeout=180,check=True)
    except Exception as exc:
        print("Recommendation history not refreshed; live release proceeds:",exc,flush=True)
    site=Path(tempfile.mkdtemp(dir=WEB,prefix="release-tmv2-"))
    try:
        day=build_site(app,site,origin,datetime.now(IST))
        verify_seal(app,day)
        record=dict(site=str(site),day=day,files=files(site))
        (app.parent/"web.json").write_text(json.dumps(record,sort_keys=True))
        return site
    except BaseException:
        shutil.rmtree(site)
        raise


def rebuild(app):
    subprocess.run([PY,"-B",app/"open_dashboard.py","--headless"],cwd=app,timeout=7200,check=True)
    # Refresh the independent comparison feed even on the cached-stock fast path.
    target=verify_feed(app)
    command=[PY,"-B","-c","from pathlib import Path; from trinity_mid_history import refresh; import sys; refresh(Path.cwd(),sys.argv[1],offline=len(sys.argv)>2)",target]
    try:
        subprocess.run(command,cwd=app,timeout=180,check=True)
    except (subprocess.SubprocessError,OSError):
        # Benchmark availability must not hold up the strategy or EOD marks.
        # Repack only existing validated closes against the new target.
        print("MidSmall provider refresh interrupted; retaining verified closes.",flush=True)
        subprocess.run(command+["offline"],cwd=app,timeout=30,check=True)


def candidate():
    origin=public_origin()
    check(PY.exists() and shutil.which("node") and int(run("node","-p","process.versions.node.split('.')[0]"))>=18,
          "Python venv and Node 18+ required")
    run(PY,"-c","import requests,cryptography,pandas,numpy,yfinance; import sys; assert sys.version_info>=(3,11)")
    src=ACTIVE.resolve(strict=True)/"app" if ACTIVE.is_symlink() else OLD
    check(src.is_dir() and src.resolve().is_relative_to(BASE.resolve()),"Review private app")
    check(not any(p.is_symlink() for p in src.rglob("*")),"Review linked app paths")
    total=sum(p.stat().st_size for p in src.rglob("*") if p.is_file())
    check(shutil.disk_usage(V2).free>2*total+2**30,"Need space for isolated app and recovery copy")
    folder=Path(tempfile.mkdtemp(dir=V2,prefix="slot-"))
    app=folder/"app"
    archive_price_backups(src)
    shutil.copytree(src,app,ignore=shutil.ignore_patterns(*SLOT_COPY_IGNORE))
    for name in list(verify_code(SRC))+[MANIFEST]:
        dst=app/name
        dst.parent.mkdir(exist_ok=True,parents=True)
        shutil.copy2(SRC/name,dst)
    verify_code(app)
    rebuild(app)
    verify_code(app)
    stage(app,origin)
    return folder


def check_stage(folder):
    verify_code(folder/"app")
    record=json.loads((folder/"web.json").read_text())
    site=Path(record["site"])
    check(site.parent==WEB and site.name.startswith("release-tmv2-") and not site.is_symlink()
          and files(site)==record["files"],"Staged assets changed")
    check(verify_feed(site,datetime.now(IST))==record["day"],"Stale release")
    return site


def dropin(service):
    return Path("/etc/systemd/system")/(service+".service.d")/"90-trinity-v2.conf"


def service_files(directory,origin,owner):
    app=ACTIVE/"app"
    for name,cmd in zip(SERVICES,("trinity_free_quotes.py",f"ops/telegram_compact.py --run --root {LIVE} --state {V2}/trinity-v2.sqlite3",
                                  "ops/trinity_v2_release.py refresh")):
        lines=["[Service]",f"WorkingDirectory={app}","UMask=0077",
               f"Environment=TRINITY_PUBLIC_ORIGIN={origin}",f"Environment=TRINITY_LEDGER_OWNER={owner}",
               f"Environment=TRINITY_LEDGER_DIR={V2}/private",f"Environment=TRINITY_LEDGER_KEY={V2}/account.key",
               f"Environment=TRINITY_CALENDAR_DIR={V2}/calendar","ExecStart=",
               f"ExecStart={PY} -Bu {app}/{cmd}"]
        if two_user_mode():
            lines=[line.replace("trinity-v2.sqlite3","trinity-v2-users.sqlite3") for line in lines if "TRINITY_LEDGER_" not in line]
            lines.extend([f"Environment=PATH={V2}/bin:/usr/local/bin:/usr/bin:/bin","Environment=TRINITY_TWO_USER=1",f"Environment=TRINITY_AUTH_DIR={V2}/auth",
                          f"Environment=TRINITY_ACCOUNTS_DIR={V2}/accounts",
                          "UnsetEnvironment=TRINITY_LEDGER_DIR TRINITY_LEDGER_KEY TRINITY_LEDGER_OWNER"])
        if name=="trinity-telegram":
            lines.insert(2,f"EnvironmentFile={OPS}/telegram/bot.env")
        (directory/name).write_text("\n".join(lines)+"\n")


def ctl(*args):
    run("sudo","systemctl",*args)


def override_exists(file):
    # The service account may lack search permission on a root-only drop-in directory.
    if file.parent.parent != Path("/etc/systemd/system"):
        check(not file.is_symlink(),"Linked service override")
        return file.exists()
    check(file in [dropin(n) for n in SERVICES],"Unknown override path")
    for path,kind in ((file.parent,0o040000),(file,0o100000)):
        result=subprocess.run(["sudo","-n","/usr/bin/stat","-c","%f %u","--",str(path)],
            capture_output=True,text=True,timeout=10,env=dict(os.environ,LC_ALL="C"))
        if result.returncode:
            if result.returncode==1 and result.stderr.rstrip().endswith(": No such file or directory"):
                return False
            raise RuntimeError("Cannot inspect "+str(path))
        bits,uid=result.stdout.split()
        mode=int(bits,16)
        check(uid=="0" and mode & 0o170000 == kind and not mode & 0o022,
              "Unsafe systemd path "+str(path))
    return True


def checkpoint(folder):
    # Both original targets remain in place. Hash all rollback files, including
    # any pre-existing service overrides, before the first service stop.
    prior=LIVE.resolve(strict=True)
    check(prior.parent==WEB and prior.name.startswith("release-"),"Unknown rollback target")
    app=ACTIVE.resolve(strict=True) if ACTIVE.is_symlink() else None
    old=folder/"previous"
    old.mkdir()
    for name in SERVICES:
        file=dropin(name)
        if override_exists(file):
            check(app,"Unexpected existing service override")
            with (old/name).open("xb") as out:
                subprocess.run(["sudo","-n","cat","--",file],stdout=out,check=True,timeout=15)
    if two_user_mode():
        access=ACCESS.read_text().strip()
        check(access in (LEGACY,NEW),"Expected dedicated Nginx include")
        (old/"access").write_text(access)
        (old/"proxy.conf").write_text(PROXY.read_text())
    record=dict(web=str(prior),slot=str(app) if app else None,files=files(prior),overrides=files(old),
                code=files((app/"app") if app else OLD))
    (folder/"rollback.json").write_text(json.dumps(record))
    return record


def verify_rollback(folder,full=False):
    record=json.loads((folder/"rollback.json").read_text())
    prior=Path(record["web"])
    check(prior.parent==WEB and prior.name.startswith("release-") and not prior.is_symlink()
          and files(prior)==record["files"] and files(folder/"previous")==record["overrides"],"Rollback checksum mismatch")
    app=Path(record["slot"]) if record["slot"] else None
    check(not app or app.parent==V2 and app.name.startswith("slot-") and app.is_dir(),"Missing previous app")
    if full:
        check(files(app/"app" if app else OLD)==record["code"],"Source checkpoint changed")
    else:
        root=app/"app" if app else OLD
        check(all((root/n).is_file() and sha(root/n)==v for n,v in record["code"].items()
                  if n.endswith((".py",".html",".css"))),"Rollback application changed")
    return record


def units(directory):
    for name in SERVICES:
        src=directory/name
        exists=override_exists(dropin(name))
        if src.is_file():
            run("sudo","install","-D","-m","0644",src,dropin(name))
        elif exists:
            run("sudo","rm","--",dropin(name))
    ctl("daemon-reload")


def stop():
    ctl("stop","trinity-refresh.timer")
    if service_state("trinity-refresh.service"):
        ctl("start","trinity-refresh.timer")
        raise RuntimeError("Refresh in progress")
    ctl("stop","trinity-telegram.service","trinity-quotes.service")


def start():
    ctl("start","trinity-quotes.service","trinity-telegram.service","trinity-refresh.timer")
    time.sleep(3)
    health()


ACCESS=Path("/etc/nginx/snippets/trinity-access.conf")
PROXY=ACCESS.with_name("v2-two-users.nginx.conf")
LEGACY="include /etc/nginx/snippets/trinity-legacy.conf;"
NEW="include /etc/nginx/snippets/v2-two-users.nginx.conf;"


API_ROUTE = "~ ^/api/(free-quotes|vault/status|vault/update)$"


def proxy_config(legacy):
    template=(HERE/"v2-two-users.nginx.conf").read_text()
    blocks=re.findall(r"location\s+"+re.escape(API_ROUTE)+r"\s*\{([^{}]*)\}",legacy)
    check(len(blocks)<=1,"Duplicate legacy quote API")
    if not blocks:
        return template
    limits=[]
    upstream=[]
    for directive in re.sub(r"#[^\n]*","",blocks[0]).split(";"):
        fields=directive.split()
        if not fields:
            continue
        name=fields[0]
        if name=="proxy_pass":
            upstream.append(fields[1:])
        elif name in ("client_max_body_size","limit_req","proxy_read_timeout"):
            check(re.fullmatch(r"[\w:=. \-]+"," ".join(fields)),"Unexpected API limits")
            limits.append(" ".join(fields)+";")
        else:
            check(name=="proxy_set_header","Unexpected legacy API directive")
    check(upstream in ([["http://127.0.0.1:8765"]],[["http://localhost:8765"]]),"Unexpected quotes upstream")
    return template.replace("# Inherited API limits","\n    ".join(limits))


def route_access(folder):
    path=folder/"access"
    if path.is_file():
        check(path.read_text().strip() in (LEGACY,NEW),"Unexpected Nginx access mode")
        snippet=folder/"proxy.conf"
        if snippet.is_file():
            check(not PROXY.is_symlink() and not snippet.is_symlink(),"Linked proxy snippet")
            run("sudo","install","-m","0644",snippet,PROXY)
        run("sudo","install","-m","0644",path,ACCESS)
        run("sudo","nginx","-t")
        run("sudo","systemctl","reload","nginx")


def rollback(folder):
    info=verify_rollback(folder)
    stop()
    if info["slot"]:
        switch(ACTIVE,Path(info["slot"]))
    elif ACTIVE.is_symlink():
        ACTIVE.unlink()
    units(folder/"previous")
    switch(LIVE,Path(info["web"]))
    route_access(folder/"previous")
    start()
    check(LIVE.resolve()==Path(info["web"]),"Check restored website")
    print("Previous site and services restored. Private V2 state retained.")



def _safe_json(path):
    check(not path.is_symlink(),"Linked release record")
    if not path.exists():
        return {}
    data=json.loads(path.read_text())
    check(isinstance(data,dict),"Invalid release record")
    return data


def _child_dir(parent,raw):
    if not isinstance(raw,str) or not raw:
        return None
    p=Path(raw)
    if p.is_symlink() or not p.is_dir():
        return None
    resolved=p.resolve()
    if resolved.parent!=parent.resolve():
        return None
    return resolved


def _sealed_history(app_dir):
    paths=set()
    vault=app_dir/"trinity_data_vault"
    if vault.is_dir() and not vault.is_symlink():
        for p in vault.rglob("*.zip"):
            if p.is_file() and not p.is_symlink():
                paths.add((str(p.relative_to(app_dir)),sha(p)))
    signals=app_dir/"trinity_v2_signals"
    if signals.is_dir() and not signals.is_symlink():
        for p in signals.glob("*.json"):
            if p.is_file() and not p.is_symlink():
                paths.add((str(p.relative_to(app_dir)),sha(p)))
    return paths


def _verified_archive_digests(archive_dir):
    verified={}
    if not archive_dir.is_dir() or archive_dir.is_symlink():
        return verified
    for p in sorted(archive_dir.glob(PRICE_BACKUP_GLOB)):
        if not p.is_file() or p.is_symlink() or p.name.endswith(".sha256"):
            continue
        sidecar=archive_dir/(p.name+".sha256")
        if not sidecar.is_file() or sidecar.is_symlink():
            continue
        expected=sidecar.read_text(encoding="ascii").strip()
        if re.fullmatch(r"[a-f0-9]{64}",expected) and sha(p)==expected:
            verified[expected]=p
    return verified


def archive_price_backups(app_dir):
    """Persist unique historical price backups into V2/price_backups with SHA-256 verification."""
    if not app_dir.is_dir() or app_dir.is_symlink():
        return {}
    backups=[p for p in sorted(app_dir.glob(PRICE_BACKUP_GLOB)) if p.is_file() and not p.is_symlink()]
    if not backups:
        return {}
    archive_dir=V2/"price_backups"
    check(not archive_dir.is_symlink(),"Linked price backup archive")
    archive_dir.mkdir(mode=0o700,exist_ok=True)
    archive_dir.chmod(0o700)
    verified=_verified_archive_digests(archive_dir)
    archived={}
    for src in backups:
        digest=sha(src)
        if digest in verified:
            archived[src.name]=digest
            continue
        dest=archive_dir/src.name
        if dest.exists():
            dest=archive_dir/f"{src.name}.{digest[:12]}"
        check(not dest.is_symlink() and not dest.exists(),"Archive target already exists")
        fd,tmp_name=tempfile.mkstemp(dir=archive_dir)
        try:
            with os.fdopen(fd,"wb") as out,src.open("rb") as inp:
                shutil.copyfileobj(inp,out,1024*1024)
                out.flush()
                os.fsync(out.fileno())
            os.chmod(tmp_name,0o600)
            check(sha(Path(tmp_name))==digest,"Archived price backup checksum mismatch")
            os.replace(tmp_name,dest)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        sidecar=archive_dir/(dest.name+".sha256")
        fd_s,tmp_sha=tempfile.mkstemp(dir=archive_dir)
        try:
            with os.fdopen(fd_s,"w",encoding="ascii") as out:
                out.write(digest+"\n")
                out.flush()
                os.fsync(out.fileno())
            os.chmod(tmp_sha,0o600)
            os.replace(tmp_sha,sidecar)
        finally:
            if os.path.exists(tmp_sha):
                os.unlink(tmp_sha)
        check(sha(dest)==digest,"Persisted price backup verification failed")
        verified[digest]=dest
        archived[src.name]=digest
    return archived


def prune_releases(keep=4,dry_run=False):
    """Prune obsolete backend slots and frontend V2 releases safely.

    Must run under release.lock after successful activation. Protects:
      - active backend slot and live frontend release,
      - the newest `keep` backend slots and `keep` frontend releases,
      - rollback.json and web.json targets referenced by any retained slot,
      - any backend slot holding sealed vault/signal history absent from the active slot,
      - unique historical price backups (archived & SHA-256 verified into V2/price_backups first).
    """
    check(isinstance(keep,int) and keep>=2,"keep must be an integer >= 2")
    v2_root=V2.resolve()
    web_root=WEB.resolve()
    active_slot=ACTIVE.resolve(strict=True) if ACTIVE.is_symlink() else None
    live_web=LIVE.resolve(strict=True) if LIVE.is_symlink() else None

    slots=sorted(
        [p.resolve() for p in v2_root.glob("slot-*") if p.is_dir() and not p.is_symlink()],
        key=lambda p:(p.stat().st_mtime_ns,p.name),
        reverse=True,
    )
    web_releases=sorted(
        [p.resolve() for p in web_root.glob("release-tmv2-*") if p.is_dir() and not p.is_symlink()],
        key=lambda p:(p.stat().st_mtime_ns,p.name),
        reverse=True,
    )

    check(active_slot in slots and live_web in web_releases,"Unexpected current release")
    def pins(root):
        targets=set()
        for link in root.iterdir():
            if link.is_symlink():
                dest=link.resolve()
                if dest!=root and dest.is_relative_to(root):
                    targets.add(root/dest.relative_to(root).parts[0])
        return targets

    keep_slots=set()
    if active_slot and active_slot.parent==v2_root:
        keep_slots.add(active_slot)
        rb_slot=_child_dir(v2_root,_safe_json(active_slot/"rollback.json").get("slot"))
        if rb_slot:
            keep_slots.add(rb_slot)
    for p in slots:
        if len(keep_slots)>=keep:
            break
        keep_slots.add(p)

    keep_slots.update(pins(v2_root).intersection(slots))
    active_history=_sealed_history(active_slot/"app") if active_slot else set()
    skipped_unique=[]
    archived_backups={}
    for p in slots:
        if p in keep_slots:
            continue
        if active_slot is None or (_sealed_history(p/"app") - active_history):
            keep_slots.add(p)
            skipped_unique.append(p.name)
            continue
        if dry_run:
            for bp in sorted((p/"app").glob(PRICE_BACKUP_GLOB)):
                if bp.is_file() and not bp.is_symlink():
                    archived_backups[bp.name]=sha(bp)
        else:
            try:
                archived=archive_price_backups(p/"app")
                if archived:
                    verified=_verified_archive_digests(V2/"price_backups")
                    check(all(d in verified for d in archived.values()),"Unverified price backup archive")
                    archived_backups.update(archived)
            except Exception:
                keep_slots.add(p)
                skipped_unique.append(p.name)

    keep_web=set()
    if live_web and live_web.parent==web_root:
        keep_web.add(live_web)
    for slot in keep_slots:
        rb_web=_child_dir(web_root,_safe_json(slot/"rollback.json").get("web"))
        if rb_web:
            keep_web.add(rb_web)
        site_web=_child_dir(web_root,_safe_json(slot/"web.json").get("site"))
        if site_web:
            keep_web.add(site_web)
    keep_web.update(pins(web_root).intersection(web_releases))
    for p in [w for w in web_releases if w!=live_web][:keep-1]:
        keep_web.add(p)

    removed_slots=[]
    for p in slots:
        if p not in keep_slots:
            if not dry_run:
                check(ACTIVE.resolve(strict=True)==active_slot and LIVE.resolve(strict=True)==live_web
                      and p not in pins(p.parent) and not p.is_symlink() and not p.is_mount(),
                      "Release references changed")
                shutil.rmtree(p)
            removed_slots.append(p.name)

    removed_web=[]
    for p in web_releases:
        if p not in keep_web:
            if not dry_run:
                check(ACTIVE.resolve(strict=True)==active_slot and LIVE.resolve(strict=True)==live_web
                      and p not in pins(p.parent) and not p.is_symlink() and not p.is_mount(),
                      "Release references changed")
                shutil.rmtree(p)
            removed_web.append(p.name)

    return {
        "archived_price_backups": sorted(archived_backups),
        "dry_run": bool(dry_run),
        "kept_slots": sorted(p.name for p in keep_slots),
        "kept_web": sorted(p.name for p in keep_web),
        "removed_slots": removed_slots,
        "removed_web": removed_web,
        "skipped_unique_history": sorted(skipped_unique),
    }


def deploy(before_switch=None):
    audit()
    origin,owner=config()
    run("sudo","nginx","-t")
    probe(origin)
    nginx=run("sudo","nginx","-T")
    if two_user_mode():
        check(not ACCESS.is_symlink() and "# configuration file "+str(ACCESS)+":" in nginx,"Check HTTPS access include")
        proxy=proxy_config(ACCESS.with_name("trinity-legacy.conf").read_text())
        branding=proxy[proxy.index("# Public install branding only."):proxy.index("location = /login")]
        pre_branding_proxy=proxy.replace(branding,"",1)
        prior_proxy=pre_branding_proxy.replace("location = /api/trinity-v2/auth/check {\n    return 404;\n}\n","").replace("    proxy_set_header X-Trinity-Client-IP $remote_addr;\n","")
        old_proxy=prior_proxy.replace("error_page 401 = @trinity_login;\n}\nlocation @trinity_login {\n    absolute_redirect off;\n    return 302 /login;", "error_page 401 =302 /login;")
        # Accept the exact previous reviewed snippet for one-step migration.
        legacy_cache_proxy=pre_branding_proxy.replace("# Immutable, content-addressed frontend source only; never account or market feeds.\nlocation ^~ /_ui/ {\n    auth_request /_session;\n    try_files $uri =404;\n    add_header Cache-Control \"private, max-age=31536000, immutable\";\n    add_header Vary Cookie always;\n    add_header X-Frame-Options DENY always;\n    add_header X-Content-Type-Options nosniff always;\n    add_header Referrer-Policy no-referrer always;\n    gzip on;\n    gzip_vary on;\n    gzip_types application/javascript text/javascript text/css;\n}\n","").replace(
            "    # Compress shared static dashboard assets, not the private API locations.\n    gzip on;\n    gzip_vary on;\n    gzip_types application/javascript text/javascript text/css;\n","")
        legacy_cache_prior=legacy_cache_proxy.replace("location = /api/trinity-v2/auth/check {\n    return 404;\n}\n","").replace("    proxy_set_header X-Trinity-Client-IP $remote_addr;\n","")
        legacy_cache_old=legacy_cache_prior.replace("error_page 401 = @trinity_login;\n}\nlocation @trinity_login {\n    absolute_redirect off;\n    return 302 /login;", "error_page 401 =302 /login;")
        check(not PROXY.is_symlink() and PROXY.read_text() in
              (proxy,pre_branding_proxy,prior_proxy,old_proxy,legacy_cache_proxy,legacy_cache_prior,legacy_cache_old),"Check staged HTTPS snippet")
        node=shutil.which("node",path=f"{V2}/bin:/usr/local/bin:/usr/bin:/bin")
        check(node and int(run(node,"-p","process.versions.node.split('.')[0]"))>=18,"Install service Node 18+ first")
    else:
        check(re.search(r"proxy_set_header\s+X-Trinity-Owner\s+\$remote_user\s*;",nginx),
          "Configure owner identity forwarding before deployment")
    for name in SERVICES:
        check(run("systemctl","show",name+".service","-p","User","--value")==run("id","-un"),
              "Expected the existing Trinity service user")
        check(not run("systemctl","show",name+".service","-p","ExecStartPost","--value"),
              "Review existing post-start actions")
    slot=candidate()
    site=check_stage(slot)
    overrides=slot/"overrides"
    overrides.mkdir()
    service_files(overrides,origin,owner)
    if two_user_mode():
        (overrides/"access").write_text(NEW)
        (overrides/"proxy.conf").write_text(proxy)
    checkpoint(slot)
    verify_rollback(slot,full=True)
    print("Verified rollback checkpoint",slot,flush=True)
    try:
        stop()
        if before_switch:
            before_switch()
        switch(ACTIVE,slot)
        units(overrides)
        switch(LIVE,site)
        start()
        route_access(overrides)
        if two_user_mode():
            wait_for_auth(origin)
        probe(origin,account=True)
    except BaseException:
        rollback(slot)
        raise
    try:
        pruned=prune_releases()
        if pruned["removed_slots"] or pruned["removed_web"]:
            print("Pruned obsolete releases:",len(pruned["removed_slots"]),"slots,",len(pruned["removed_web"]),"web releases",flush=True)
    except Exception as exc:
        print("WARNING: release retention failed after activation:",type(exc).__name__,exc,file=sys.stderr,flush=True)
    print("V2 activated. Check the authenticated dashboard and Telegram delivery.")


def refresh():
    check(ACTIVE.resolve()/"app"==SRC and LIVE.is_symlink(),"Not the activated slot")
    verify_code(SRC)
    origin,_=config()
    rebuild(SRC)
    verify_code(SRC)
    prior=LIVE.resolve(strict=True)
    site=stage(SRC,origin)
    check_stage(ACTIVE.resolve())
    closing = not load(site,"trinity_v2_panel_data","STRATEGY_G_PANEL_DATA").get("prelaunch")
    multi = two_user_mode()
    if closing and not multi:
        subprocess.run([PY,"-B",SRC/"trinity_ledger.py","close"],check=True,timeout=90)
    switch(LIVE,site)
    try:
        probe(origin,account=True)
    except BaseException:
        switch(LIVE,prior)
        raise
    if closing and multi:
        try:
            subprocess.run([PY,"-B",SRC/"trinity_ledger.py","close-all"],check=True,timeout=90)
        except (OSError, subprocess.SubprocessError) as exc:
            print("ERROR: shared EOD published, private close incomplete. Review and retry close-all.",
                  type(exc).__name__,file=sys.stderr,flush=True)
    # Remove only older V2 sites created by this slot's successful refreshes.
    log=ACTIVE/"published.json"
    records=json.loads(log.read_text()) if log.exists() else []
    records.append(site.name)
    while len(records)>3:
        name=records.pop(0)
        target=WEB/name
        if (re.fullmatch("release-tmv2-[a-z0-9_]+",name) and not target.is_symlink()
                and target.is_dir() and target not in (LIVE.resolve(),prior)):
            shutil.rmtree(target)
    tmp=log.with_suffix(".tmp")
    tmp.write_text(json.dumps(records))
    tmp.replace(log)


def acquire_release_lock(lock, action, timeout=300):
    # Only an interactive deploy waits. Scheduled refreshes must not queue.
    deadline = time.monotonic() + timeout
    announced = False
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if action != "deploy":
                raise
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise SystemExit("Release lock still busy. Deployment did not start. Check lslocks before retrying.") from None
            if not announced:
                print(f"Release lock busy. Waiting up to {timeout} seconds for the current job to finish...", flush=True)
                announced = True
            time.sleep(min(1, remaining))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",nargs="?",default="audit",
                        choices=["audit","stage","deploy","rollback","refresh","prune","health","verify"])
    parser.add_argument("--dry-run",action="store_true",help="Preview prune actions without deleting files")
    parsed=parser.parse_args()
    action=parsed.action
    if parsed.dry_run and action!="prune":
        parser.error("--dry-run requires prune")
    os.umask(0o077)
    if action=="verify":
        verify_code(SRC)
        print("Code manifest verified")
        return
    if action=="audit":
        audit()
        return
    if action=="health":
        os.environ["TRINITY_CALENDAR_DIR"]=str(V2/"calendar")
        health()
        probe(config()[0],account=True)
        verify_feed(LIVE.resolve(),datetime.now(IST))
        return
    check(V2.is_dir() and not V2.is_symlink() and not V2.stat().st_mode & 0o077 and
          re.fullmatch(r"/[A-Za-z0-9_./-]+",str(V2)),"Private VM configuration directory required")
    os.environ["TRINITY_CALENDAR_DIR"]=str(V2/"calendar")
    with (V2/"release.lock").open("a") as lock:
        acquire_release_lock(lock,action)
        if action=="stage":
            audit()
            slot=candidate()
            print("Private staging area",slot)
            print("Browser test directory",check_stage(slot))
        elif action=="deploy":
            deploy()
        elif action=="rollback":
            slot=ACTIVE.resolve(strict=True)
            check(ACTIVE.is_symlink() and slot.parent==V2 and slot.name.startswith("slot-"),"No V2 activation")
            rollback(slot)
        elif action=="refresh":
            refresh()
        elif action=="prune":
            print(json.dumps(prune_releases(dry_run=parsed.dry_run),sort_keys=True))


if __name__=="__main__":
    main()
