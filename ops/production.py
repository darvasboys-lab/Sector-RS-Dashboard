"""First cutover only. Run as the existing Trinity service user."""
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from urllib.parse import urlsplit

import trinity_v2_release as rel
import check_v2_vm as vm
import trinity_auth as auth
from trinity_v2_telegram import Store

V=rel.V2
check=rel.check
run=rel.run
access=rel.ACCESS
legacy=access.with_name("trinity-legacy.conf")
new=access.with_name("v2-two-users.nginx.conf")


def split_site(text,host):
    # Accept a dedicated TLS vhost with simple locations. Never rewrite a
    # shared host, another application, or complex nested routing.
    clean=re.sub(r"#[^\n]*","",text)
    blocks=list(re.finditer(r"\bserver\s*\{((?:[^{}]|\{[^{}]*\})*)\}",clean))
    targets=[b for b in blocks if re.search(r"\broot\s+/var/www/trinity-live/current/?\s*;",b[1])]
    check(len(targets)==1,"Expected one dedicated Trinity server")
    b=targets[0]
    body=b[1]
    check(re.search(r"\bserver_name\s+"+re.escape(host)+r"\s*;",body),"HTTPS hostname mismatch")
    listeners=re.findall(r"\blisten\s+([^;]+);",body)
    check(listeners and all("ssl" in a.split() and re.search(r"(?:^|:)443\b",a) for a in listeners),"Dedicated HTTPS listener required")
    check("auth_basic_user_file" in body and re.search(r"\bssl_certificate\s+",body),"Check legacy authentication and certificate")
    keep=[]
    old=[]
    remaining=body.strip()
    while remaining:
        m=re.match(r"location\s+([^{};]+)\{[^{}]*\}|[^{};]+;",remaining)
        check(m,"Unsupported Nginx nesting")
        part=m[0]
        name=part.split()[0]
        if name=="location":
            route=m[1].strip()
            check(route in ("/","= /","= /api/free-quotes","/api/free-quotes","= /api/trinity-v2/ledger","= /rs_leadership.html","= /favicon.ico")
                  or re.search(r"\b(?:deny\s+all|return\s+40[34])\s*;",part),"Unknown Nginx location")
            if re.search(r"\b(?:deny\s+all|return\s+40[34])\s*;",part):
                keep.append(part)
            else:
                old.append(part)
        elif name in ("root","index","auth_basic","auth_basic_user_file","try_files","expires"):
            old.append(part)
        elif name=="include":
            check(part.strip()=="include /etc/letsencrypt/options-ssl-nginx.conf;","Unknown include")
            keep.append(part)
        else:
            check(name.startswith(("ssl_","gzip")) or name in ("listen","server_name","http2","access_log","error_log","server_tokens","add_header","client_max_body_size","charset","sendfile","etag","limit_req","limit_conn"),"Unexpected server directive "+name)
            keep.append(part)
        remaining=remaining[m.end():].strip()
    return clean[:b.start(1)]+"\n"+"\n".join(keep)+f"\ninclude {access};\n"+clean[b.end(1):],"\n".join(old)+"\n"


def install(src,dst,mode="0644"):
    check(not dst.is_symlink(),"Linked configuration target")
    tmp=run("sudo","mktemp",str(dst.parent/".trinity-XXXXXXXX"))
    run("sudo","install","-m",mode,src,tmp)
    run("sudo","mv","-T",tmp,dst)


def prepare_proxy(origin,backup):
    run("sudo","nginx","-t")
    cfg=run("sudo","nginx","-T")
    if "# configuration file "+str(access)+":" in cfg:
        check(access.read_text().strip()==rel.LEGACY and rel.sha(new)==rel.sha(rel.HERE/new.name),"Unexpected existing proxy")
        return
    sections=re.split(r"^# configuration file ([^\n]+):\n",cfg,flags=re.M)
    files=[Path(p).resolve() for p,body in zip(sections[1::2],sections[2::2])
           if re.search(r"\broot\s+/var/www/trinity-live/current/?\s*;",body)]
    check(len(files)==1,"Cannot identify unique Nginx file")
    site=files[0]
    check(site.parent in [Path("/etc/nginx")/d for d in ("conf.d","sites-enabled","sites-available")]
          and site.stat().st_uid==0 and not site.stat().st_mode & 0o022,"Review site ownership")
    original=site.read_text()
    updated,old=split_site(original,urlsplit(origin).hostname)
    check(not any(p.exists() or p.is_symlink() for p in (access,legacy,new)),"Conflicting Nginx snippets")
    (backup/"original").write_text(original)
    (backup/"site").write_text(updated)
    (backup/"legacy").write_text(old)
    (backup/"pointer").write_text(rel.LEGACY+"\n")
    mode=oct(site.stat().st_mode & 0o777)[2:]
    # No reload until the new app has started. Test both modes first.
    made=[]
    try:
        for src,path in [(backup/"legacy",legacy),(rel.HERE/new.name,new),(backup/"pointer",access)]:
            install(src,path)
            made.append(path)
        check(site.read_text()==original,"Concurrent site edit")
        install(backup/"site",site,mode)
        run("sudo","nginx","-t")
        (backup/"next").write_text(rel.NEW+"\n")
        install(backup/"next",access)
        run("sudo","nginx","-t")
        install(backup/"pointer",access)
    except BaseException:
        if site.read_text()==updated:
            install(backup/"original",site,mode)
        for path in made:
            run("sudo","rm","--",path)
        raise


def seed_bot(backup):
    old=rel.OPS/"telegram/alerts.sqlite"
    dest=V/"trinity-v2-users.sqlite3"
    check(old.is_file() and not old.is_symlink(),"Legacy Telegram state missing")
    with closing(sqlite3.connect(old.as_uri()+"?mode=ro",uri=True)) as src,closing(sqlite3.connect(backup/"alerts.sqlite")) as copy:
        src.backup(copy)
        check(copy.execute("pragma integrity_check").fetchone()==("ok",),"Bot backup failed")
        values={k:json.loads(v) for k,v in copy.execute("SELECT k,v FROM kv WHERE k IN ('owner','offset','group','paused')")}
    check(re.fullmatch(r"[1-9]\d*",str(values.get("owner"))),"Unknown Telegram operator")
    check(re.fullmatch(r"-[1-9]\d*",str(values.get("group"))),"Pair legacy group before cutover")
    check(not dest.is_symlink(),"Invalid bot state")
    store=Store(dest)
    with closing(store.db),store.db:
        check(store.get("owner",values["owner"])==values["owner"],"Bot owner mismatch")
        check(not store.get("last"),"Existing V2 bot state needs review")
        for k,v in values.items():
            store.put(k,v)
        store.put("strategy","v2")


def main():
    os.umask(0o077)
    check(os.getuid()!=0 and sys.stdout.isatty(),"Use a private SSH terminal as service user")
    check(not V.is_symlink(),"Linked configuration")
    V.mkdir(mode=0o700,exist_ok=True)
    check(auth.private(V) and not rel.ACTIVE.is_symlink(),"First installation only")
    os.environ.update(TRINITY_TWO_USER="1",TRINITY_AUTH_DIR=str(V/"auth"),
                      TRINITY_ACCOUNTS_DIR=str(V/"accounts"),TRINITY_CALENDAR_DIR=str(V/"calendar"))
    lock=(V/"release.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    origin=vm.origin()
    if not (V/"origin").exists():
        (V/"origin").write_text(origin+"\n")
    check(not any((V/"private"/name).exists() for name in ("actual-v2.sqlite3","actual-v2.enc")),"Existing server ledger needs explicit mapping")
    backup=Path(tempfile.mkdtemp(dir=V,prefix="before-production-"))
    print("Private backup",backup)
    vm.work=backup
    vm.log=(backup/"node.log").open("a")
    print(vm.node())
    binary=Path(shutil.which("node")).resolve()
    target=V/"bin"
    target.mkdir(mode=0o700,exist_ok=True)
    check(auth.private(target),"Check private runtime folder")
    shutil.copyfile(binary,backup/"runtime")
    (backup/"runtime").chmod(0o700)
    (backup/"runtime").replace(target/"node")
    os.environ["PATH"]=str(target)+":"+os.environ["PATH"]
    subprocess.run(["bash","ops/test_v2_offline.sh"],cwd=rel.SRC,env=dict(os.environ,PYTHON=str(rel.PY)),check=True)
    rel.audit()
    run("sudo","-n","true")
    shutil.copyfile(rel.OPS/"telegram/bot.env",backup/"bot.env")
    check(not (V/"trinity-v2-users.sqlite3").is_symlink(),"Linked state")
    check((rel.OPS/"telegram/alerts.sqlite").is_file(),"Missing old bot state")
    prepare_proxy(origin,backup)
    if not (V/"auth/users.sqlite3").exists():
        for user,code in auth.initialize().items():
            print("PRIVATE — save once",user,code,flush=True)
    else:
        auth.registered()
        print("Using existing accounts. No setup codes rotated.")
    signal.signal(signal.SIGHUP,signal.SIG_IGN)
    rel.deploy(before_switch=lambda:seed_bot(backup))
    print("Production switched",origin,"Rollback directory",rel.SRC)


if __name__=="__main__":
    main()
