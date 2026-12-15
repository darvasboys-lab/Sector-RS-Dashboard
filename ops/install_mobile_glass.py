"""Install reviewed frontend assets only; preserve local HTML, nav, ledger and services."""
import argparse, fcntl, hashlib, json, os, re, shutil, stat, subprocess, tempfile
from pathlib import Path

REV="26c7e1933276d565b80bd9ce57eb09935b678182"
FILES={
"trinity_v2_strategy_g_panel.js":(("9d8a1c84a7c5ad39f28efd991cd7ea0764315ed9502f6bd64856d87389b14ff8","c609ab235e51ebb4d12ff13df3f46c28b953ed51831c3d09a72f1d6d0a73524f","cd1a0aa7f606c198710156eb8547e3a8492befdce8af7743cd5221b5cac4de02"),"7b2f3262768bd570aeff44104f10c77172f6ba7838b8dcff6cae91e5bbffd05c"),
"trinity_v2_free_quotes.js":(("58b2257e1a5ba6393264ff86aec310241e393eb165cf0d5ba544a4cc3266f28e","b6519576ba7a0a20cd91faa7c154c726393b77139250bc4c32fd88bf49ed2eba","b527e4b98486baa1a92949363a22c976919d5e67a4c9180d1d311e3dea7b7182"),"86467120cf0257a9d074f1542c381c81c9eed36b214fc92d03c08497b2592943")}
TEST="test_trinity_mobile_sort.js"
TEST_HASH="c9d11ec46247d0115ef29ce8364c68c2684f77912512288a08981614cccf0cb4"
LOCAL=b'location.origin==="http://127.0.0.1:8765"'
def check(ok,msg):
    if not ok: raise RuntimeError(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
def download(name,want,folder):
    f=folder/name
    subprocess.run(["curl","-q","-fsSL","--proto","=https","--proto-redir","=https","--retry","2","--max-time","45",f"https://raw.githubusercontent.com/darvasboys-lab/Sector-RS-Dashboard/{REV}/{name}","-o",str(f)],check=True)
    data=f.read_bytes();check(sha(data)==want,"Download checksum mismatch: "+name)
    return data
def atomic(p,data,mode=None):
    if mode is None: mode=stat.S_IMODE(p.stat().st_mode)
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
        tmp=Path(f.name)
        try:
            os.fchmod(f.fileno(),mode);f.write(data);f.flush();os.fsync(f.fileno())
            os.replace(tmp,p)
        finally: tmp.unlink(missing_ok=True)
def switch(link,target):
    with tempfile.TemporaryDirectory(dir=link.parent) as t:
        pointer=Path(t)/"pointer";pointer.symlink_to(target);os.replace(pointer,link)
def main():
    p=argparse.ArgumentParser();p.add_argument("--apply",action="store_true");args=p.parse_args()
    os.umask(0o077)
    base=Path.home()/"Trinity/v2";active=base/"current"
    web=Path("/var/www/trinity-live");live=web/"current"
    check(os.getuid()!=0 and active.is_symlink() and live.is_symlink(),"Expected production service user and active release")
    app=(active/"app").resolve();site=live.resolve()
    check(app.is_relative_to(base.resolve()) and site.parent==web and site.name.startswith("release-tmv2-"),"Unexpected active paths")
    manifest=app/"ops/v2-release.json";webrec=app.parent/"web.json";published=app.parent/"published.json"
    check(not any(f.is_symlink() for f in [manifest,webrec,published]),"Unexpected linked metadata")
    with (base/"release.lock").open("a") as lock, tempfile.TemporaryDirectory(dir=base,prefix="live-return-check-") as folder:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        check(subprocess.run(["systemctl","is-active","--quiet","trinity-refresh.service"]).returncode!=0,"Refresh running; retry after completion")
        folder=Path(folder)
        original=manifest.read_bytes();meta=json.loads(original)
        for name,digest in meta["files"].items():
            f=app/name
            check(f.resolve().is_relative_to(app) and not f.is_symlink() and sha(f.read_bytes())==digest,"Active source checksum mismatch: "+name)
        source={};updates={};public={}
        for name,(old,new) in FILES.items():
            a=app/name;b=site/name
            check(a.is_file() and b.is_file() and not a.is_symlink() and not b.is_symlink(),"Missing or linked asset: "+name)
            source[name]=a.read_bytes()
            check(sha(source[name]) in old and meta["files"][name]==sha(source[name]),"Newer or different source; no changes: "+name)
            actual=b.read_bytes()
            updates[name]=download(name,new,folder)
            if name=="trinity_v2_free_quotes.js":
                matches=re.findall(rb'location\.origin==="https://[A-Za-z0-9.-]+(?::[0-9]+)?"',actual)
                check(len(matches)==1 and source[name].count(LOCAL)==1 and updates[name].count(LOCAL)==1,"Unexpected public origin guard")
                guard=matches[0]
                check(actual==source[name].replace(LOCAL,guard),"Local quote-client modifications detected; abort")
                public[name]=updates[name].replace(LOCAL,guard)
            else:
                check(actual==source[name],"Local frontend modifications detected; abort: "+name)
                public[name]=updates[name]
        download(TEST,TEST_HASH,folder)
        download("test_trinity_gem_returns.js","4d55f66d3b1b89aa0c6ca9b4ca468080ca987459572fdfbdf80253816282ecad",folder)
        node=shutil.which("node",path=str(base/"bin")+":/usr/local/bin:/usr/bin:/bin")
        check(node,"Node missing")
        for name in FILES: subprocess.run([node,"--check",str(folder/name)],check=True)
        subprocess.run([node,str(folder/TEST)],cwd=folder,check=True)
        subprocess.run([node,str(folder/"test_trinity_gem_returns.js")],cwd=folder,check=True)
        print("PASS: source and live asset checks, origin preservation, JS syntax, basket, ranking and live animation assertions",flush=True)
        if not args.apply:
            print("Preflight only: no production changes");return
        check(active.resolve()/ "app"==app and live.resolve()==site and manifest.read_bytes()==original,"Release changed during check")
        check(not any(f.is_symlink() for f in site.rglob("*")),"Unexpected symlink within current website")
        total=sum(f.stat().st_size for f in site.rglob("*") if f.is_file())
        check(shutil.disk_usage(web).free>total+256*1024**2,"Insufficient space for website checkpoint")
        backup=Path(tempfile.mkdtemp(dir=base,prefix="mobile-glass-backup-"))
        for name,data in source.items(): (backup/name).write_bytes(data)
        (backup/"v2-release.json").write_bytes(original)
        priorrec=webrec.read_bytes() if webrec.exists() else None
        priorpub=published.read_bytes() if published.exists() else None
        if priorrec is not None: (backup/"web.json").write_bytes(priorrec)
        if priorpub is not None: (backup/"published.json").write_bytes(priorpub)
        (backup/"previous-site.txt").write_text(str(site)+"\n")
        candidate=Path(tempfile.mkdtemp(dir=web,prefix="release-tmv2-"))
        switched=False
        try:
            # Copy existing site, not repository HTML. Retain local Executor/navigation additions.
            shutil.copytree(site,candidate,dirs_exist_ok=True)
            candidate.chmod(0o755)
            for name,data in public.items(): atomic(candidate/name,data)
            check((candidate/"rs_leadership.html").read_bytes()==(site/"rs_leadership.html").read_bytes(),"HTML unexpectedly changed")
            for name,data in updates.items():
                atomic(app/name,data)
                meta["files"][name]=sha(data)
            atomic(manifest,(json.dumps(meta,indent=2)+"\n").encode())
            subprocess.run([str(Path.home()/"Trinity/.venv311/bin/python"),"-B",str(app/"ops/trinity_v2_release.py"),"verify"],check=True)
            # The whole current site is preserved except the two verified mobile scripts.
            files={str(x.relative_to(candidate)):sha(x.read_bytes()) for x in sorted(candidate.rglob("*")) if x.is_file()}
            oldrecord=json.loads(priorrec) if priorrec else {}
            data=(candidate/"trinity_v2_panel_data.js").read_text().split("=",1)[1].strip().rstrip(";")
            oldrecord.update(site=str(candidate),day=json.loads(data)["date"],files=files)
            atomic(webrec,json.dumps(oldrecord,sort_keys=True).encode(),0o600)
            records=json.loads(priorpub) if priorpub else []
            check(isinstance(records,list),"Invalid publication log")
            for name in [site.name,candidate.name]:
                if name not in records: records.append(name)
            atomic(published,json.dumps(records).encode(),0o600)
            switch(live,candidate);switched=True
            check(live.resolve()==candidate and all((live/n).read_bytes()==v for n,v in public.items()),"Live asset verification failed")
        except BaseException:
            if switched: switch(live,site)
            for name,data in source.items(): atomic(app/name,data)
            atomic(manifest,original)
            for path,data in [(webrec,priorrec),(published,priorpub)]:
                if data is None: path.unlink(missing_ok=True)
                else: atomic(path,data,0o600)
            shutil.rmtree(candidate)
            raise
        print("SUCCESS: Frosted glass mobile Home published. No service restart or DB writes.",flush=True)
        print("Previous site:",site);print("Source backup:",backup)
        print("Refresh browser; confirm actual UI and missing-quote behavior.")
if __name__=="__main__":main()
