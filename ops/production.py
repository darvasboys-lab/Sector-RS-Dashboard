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


def plain(text):
    # Mask comments and regex quantifiers without moving server block offsets.
    return re.sub(r"""'[^'\n]*'|"[^"\n]*"|#[^\n]*|\{\d+(?:,\d*)?\}""",
                  lambda m:" "*len(m[0]) if m[0].startswith("#") else
                  m[0].replace("{","_").replace("}","_"),text)


def candidates(text,host):
    clean=plain(text)
    for b in re.finditer(r"\bserver\s*\{((?:[^{}]|\{[^{}]*\})*)\}",clean):
        body=b[1]
        names=re.findall(r"\bserver_name\s+([^;]+);",body)
        if [n.strip().strip(chr(34)+chr(39)).lower() for n in names]!=[host.lower()]:
            continue
        if not re.search(r"\blisten\s+(?:[^;\s]+:)?443\s+[^;]*\bssl\b",body):
            continue
        roots=re.findall(r"""\b(?:root|alias)\s+["']?([^"'\s;]+)["']?\s*;""",body)
        if not roots or not any(Path(p)==rel.LIVE or
                (Path(p).is_absolute() and Path(p).resolve()==rel.LIVE.resolve()) for p in roots):
            continue
        yield b


def identify(cfg,host):
    sections=re.split(r"(?m)^\s*#\s*configuration file\s+(/[^\n]+?):[ \t]*\r?$",cfg)
    matched=set()
    counts=[]
    for p,body in zip(sections[1::2],sections[2::2]):
        hits=list(candidates(body,host))
        if hits:
            matched.add(Path(p).resolve())
        if "trinity-live" in body or host in body:
            counts.append(f"{Path(p).name} host={host in body} Trinity={'trinity-live' in body} TLS={'443' in body} matches={len(hits)}")
    if not matched:
        # A distribution may format dump headings differently. Require the
        # exact enabled file to appear in the active dump as well.
        for folder in (Path("/etc/nginx/sites-enabled"),Path("/etc/nginx/conf.d")):
            for path in folder.glob("*"):
                if not path.is_file() or not os.access(path,os.R_OK):
                    continue
                text=path.read_text(errors="replace").strip()
                if text and text in cfg and list(candidates(text,host)):
                    matched.add(path.resolve())
    check(len(matched)==1,"HTTPS site selection stopped before edits. "+str(len(matched))+
          " matching files. "+" | ".join(counts[:8]))
    return matched.pop()


def split_site(text,host):
    # Accept a dedicated TLS vhost with simple locations. Never rewrite a
    # shared host, another application, or complex nested routing.
    targets=list(candidates(text,host))
    check(len(targets)==1,"Expected one dedicated Trinity server")
    b=targets[0]
    body=text[b.start(1):b.end(1)]
    listeners=re.findall(r"\blisten\s+([^;]+);",body)
    check(listeners and all("ssl" in a.split() and re.search(r"(?:^|:)443\b",a) for a in listeners),"Dedicated HTTPS listener required")
    check("auth_basic_user_file" in body and re.search(r"\bssl_certificate\s+",body),"Check legacy authentication and certificate")
    keep=[]
    old=[]
    remaining=body.strip()
    while remaining:
        if remaining.startswith("#"):
            remaining=remaining.partition("\n")[2].strip()
            continue
        m=re.match(r"location\s+([^{};]+)\{[^{}]*\}|[^{};]+;",plain(remaining))
        check(m,"Unsupported Nginx nesting")
        part=remaining[:m.end()]
        name=part.split()[0]
        if name=="location":
            route=" ".join(m[1].split())
            path=re.sub(r"^(?:=|\^~) ","",route).strip("\"'")
            contents=plain(part).split("{",1)[1].rsplit("}",1)[0]
            directives=[v.strip() for v in contents.split(";") if v.strip()]
            keys={d.split()[0] for d in directives}
            blocked=any(re.fullmatch(r"return\s+40[34]",d) for d in directives) or (
                "deny all" in directives and not keys & {"allow","satisfy","proxy_pass","rewrite","return"})
            if blocked:
                keep.append(part)
            elif route==rel.API_ROUTE or path in ("/","/api/free-quotes","/api/trinity-v2/ledger","/rs_leadership.html","/favicon.ico"):
                old.append(part)
            elif (path.startswith(("/price_chart_cache/","/rs-")) or
                  path.endswith((".js",".css",".html")) or
                  (route.startswith(("~ ","~* ")) and
                   re.search(r"(?:js|css|html|price_chart_cache|rs-)",route))) and (
                  keys <= {"try_files","expires","add_header","etag","access_log","log_not_found",
                           "gzip","gzip_static","default_type","index","sendfile","open_file_cache"}):
                # V2 serves the same static root via its authenticated catch-all.
                old.append(part)
            else:
                label=re.sub(r"[A-Za-z0-9_-]{26,}","[redacted]",route.split("?")[0])[:90]
                raise RuntimeError("Unrecognized HTTPS location "+label+" directives "+
                    ",".join(sorted(k for k in keys if re.fullmatch("[a-z_]+",k))))
        elif name in ("root","index","auth_basic","auth_basic_user_file","try_files","expires"):
            old.append(part)
        elif name=="include":
            check(part.strip()=="include /etc/letsencrypt/options-ssl-nginx.conf;","Unknown include")
            keep.append(part)
        else:
            check(name.startswith(("ssl_","gzip")) or name in ("listen","server_name","http2","access_log","error_log","server_tokens","add_header","client_max_body_size","charset","sendfile","etag","limit_req","limit_conn"),"Unexpected server directive "+name)
            keep.append(part)
        remaining=remaining[m.end():].strip()
    return text[:b.start(1)]+"\n"+"\n".join(keep)+f"\ninclude {access};\n"+text[b.end(1):],"\n".join(old)+"\n"


def install(src,dst,mode="0644"):
    check(not dst.is_symlink(),"Linked configuration target")
    tmp=run("sudo","mktemp",str(dst.parent/".trinity-XXXXXXXX"))
    run("sudo","install","-m",mode,src,tmp)
    run("sudo","mv","-T",tmp,dst)


def prepare_proxy(origin,backup):
    run("sudo","nginx","-t")
    cfg=run("sudo","nginx","-T")
    if "# configuration file "+str(access)+":" in cfg:
        check(access.read_text().strip()==rel.LEGACY and new.read_text()==rel.proxy_config(legacy.read_text()),"Unexpected existing proxy")
        return
    host=urlsplit(origin).hostname
    site=identify(cfg,host)
    print("Selected HTTPS site",site,flush=True)
    check(site.parent in [Path("/etc/nginx")/d for d in ("conf.d","sites-enabled","sites-available")]
          and site.stat().st_uid==0 and not site.stat().st_mode & 0o022,"Review site ownership")
    original=site.read_text()
    updated,old=split_site(original,urlsplit(origin).hostname)
    check(not any(p.exists() or p.is_symlink() for p in (access,legacy,new)),"Conflicting Nginx snippets")
    (backup/"original").write_text(original)
    (backup/"site").write_text(updated)
    (backup/"legacy").write_text(old)
    (backup/new.name).write_text(rel.proxy_config(old))
    (backup/"pointer").write_text(rel.LEGACY+"\n")
    mode=oct(site.stat().st_mode & 0o777)[2:]
    # No reload until the new app has started. Test both modes first.
    made=[]
    try:
        for src,path in [(backup/"legacy",legacy),(backup/new.name,new),(backup/"pointer",access)]:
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
    # Telegram has been stopped by deploy(). An interrupted DELETE-mode
    # transaction can leave a hot journal; SQLite must recover it before backup.
    # mode=rw permits recovery but refuses to create a missing source database.
    with closing(sqlite3.connect(old.as_uri()+"?mode=rw",uri=True,timeout=15)) as src,closing(sqlite3.connect(backup/"alerts.sqlite",timeout=15)) as copy:
        check(src.execute("pragma integrity_check").fetchone()==("ok",),"Legacy bot database integrity failed")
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


def renew_pending(root):
    with auth.transaction(root=root) as db:
        rows=db.execute("SELECT id FROM users WHERE pw IS NULL AND setup IS NOT NULL").fetchall()
        check({r[0] for r in rows}==set(auth.USERS),"Existing enrollment requires review")
        codes={u:auth.secret("SETUP") for u in auth.USERS}
        for user,code in codes.items():
            db.execute("UPDATE users SET setup=? WHERE id=?",(auth.digest(code),user))
        return codes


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
    os.environ["PATH"]=str(V/"bin")+":"+os.environ["PATH"]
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
    print("HTTPS configuration verified")
    if not (V/"auth/users.sqlite3").exists():
        codes=auth.initialize()
    else:
        codes=renew_pending(V)
    print("New private setup codes issued. Old codes are invalid.")
    for user,code in codes.items():
        print("PRIVATE — save once",user,code,flush=True)
    input("Save both codes privately, then press Enter to activate: ")
    print("\033[2J\033[3J\033[H",end="",flush=True)
    signal.signal(signal.SIGHUP,signal.SIG_IGN)
    rel.deploy(before_switch=lambda:seed_bot(backup))
    print("Production switched",origin,"Rollback directory",rel.SRC)


if __name__=="__main__":
    try:
        main()
    except RuntimeError as exc:
        raise SystemExit("Installation stopped: "+str(exc)) from None
