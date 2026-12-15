"""Install reviewed frontend assets only; preserve local HTML, nav, ledger and services."""
import argparse, fcntl, hashlib, json, os, re, shutil, stat, subprocess, tempfile
from pathlib import Path

REV="a9bd74c0b8f394cbbbff3d8a3429ecb29d79b594"
FILES={
"trinity_v2_strategy_g_panel.js":(("884f4936497cd666bc7d4bc17045a28b8941ed9dd6dfaab224386fb1a58f99f6","885ca4dde79280d09653dc8ce03d9f0b0d51cc044df3496c0724c8c1658d863d","5d82ff96a41f9023df4a83c68048b0373efba37f1fbe66d93f2a1dc365ba29e5"),"1d6b98fa476f47067645cac39cbf814484fbf189440458f4acddcdb15cf65732"),
"trinity_v2_free_quotes.js":(("86467120cf0257a9d074f1542c381c81c9eed36b214fc92d03c08497b2592943",),"7d59b5b6ceb5b1b31c1ba8b903619147754f58c66fa27a9e1464e6d0c2dadbb6")}
BACKEND="trinity_free_quotes.py"
BACKEND_PATCH="ops/compact_home_backend.py"
BACKEND_BLOB="6ef91a6a1f73eb67e884e5e07967dfb7fa431a14"
TEST="test_trinity_gem_returns.js"
TEST_HASH="4d55f66d3b1b89aa0c6ca9b4ca468080ca987459572fdfbdf80253816282ecad"
LOCAL=b'location.origin==="http://127.0.0.1:8765"'
def check(ok,msg):
    if not ok: raise RuntimeError(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
def download(name,want,folder):
    f=folder/name;f.parent.mkdir(parents=True,exist_ok=True)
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
        panel=updates["trinity_v2_strategy_g_panel.js"].decode("utf-8")
        check(all(marker in panel for marker in ["sg-hero-summary","sg-expand-toggle","sg-mobile-detail","sg-mini-sell","sg-mini-wait","aria-expanded","position:fixed!important;top:auto!important","background:#e3ebe8!important;color:#174c3d!important","backdrop-filter:none!important"]),"Missing mobile safety/layout markers")
        download(TEST,TEST_HASH,folder)
        download("test_trinity_mobile_sort.js","c9d11ec46247d0115ef29ce8364c68c2684f77912512288a08981614cccf0cb4",folder)
        patchfile=folder/BACKEND_PATCH;patchfile.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run(["curl","-q","-fsSL","--proto","=https","--proto-redir","=https","--retry","2","--max-time","45",f"https://raw.githubusercontent.com/darvasboys-lab/Sector-RS-Dashboard/{REV}/{BACKEND_PATCH}","-o",str(patchfile)],check=True)
        check(subprocess.check_output(["git","hash-object",str(patchfile)],text=True).strip()==BACKEND_BLOB,"Backend patch checksum mismatch")
        patchraw=patchfile.read_bytes()
        scope={"__name__":"compact_home_backend"}
        exec(compile(patchraw,BACKEND_PATCH,"exec"),scope)
        path=app/BACKEND
        check(path.is_file() and not path.is_symlink() and BACKEND in meta["files"],"Backend not tracked")
        source[BACKEND]=path.read_bytes()
        check(sha(source[BACKEND])==meta["files"][BACKEND],"Backend manifest mismatch")
        updates[BACKEND]=scope["check"](source[BACKEND],path)
        # Test the exact index parser without any external HTTP request.
        from datetime import datetime,timedelta,timezone,time as clocktime
        ist=timezone(timedelta(hours=5,minutes=30))
        ns={"datetime":datetime,"IST":ist,"clocktime":clocktime,"re":re,"num":lambda x:float(x) if x is not None else None}
        exec(scope["INDEX_CODE"],ns)
        now=datetime(2026,12,15,12,30,tzinfo=ist)
        payload={"timestamp":"15-Dec-2026 12:29:00","data":[{"indexSymbol":"NIFTY MIDSML 400","last":202,"previousClose":200}]}
        check(abs(ns["nse_mid_parse"](payload,now,True)["changePct"]-1)<1e-9,"Index calculation")
        check(ns["nse_mid_parse"](payload,now+timedelta(minutes=4),True) is None,"Stale index")
        payload["data"][0]["indexSymbol"]="NIFTY 50"
        check(ns["nse_mid_parse"](payload,now,True) is None,"Wrong index")
        node=shutil.which("node",path=str(base/"bin")+":/usr/local/bin:/usr/bin:/bin")
        check(node,"Node missing")
        for name in FILES: subprocess.run([node,"--check",str(folder/name)],check=True)
        subprocess.run([node,str(folder/TEST)],cwd=folder,check=True)
        subprocess.run([node,str(folder/"test_trinity_mobile_sort.js")],cwd=folder,check=True)
        subprocess.run([node,"-e",'''const assert=require("node:assert/strict"),{basketSeries,savedMid}=require("./trinity_v2_free_quotes.js");
const t=Date.parse("2026-12-15T09:15:00+05:30"),session="2026-12-15",rows=[{quantity:2,mark:{prior:100},bars:[[t,110],[t+60000,120]]},{quantity:1,mark:{prior:200},bars:[[t,220],[t+120000,210]]}];
const series=basketSeries(rows,session,true);assert.equal(series.length,1);assert.ok(Math.abs(series[0][1]-10)<1e-9);assert.deepEqual(basketSeries(rows,"2026-12-14",true),[]);assert.equal(savedMid({}),null);
console.log("PASS: actual matched-minute series and index source gate");'''],cwd=folder,check=True)
        print("PASS: pinned assets, source compatibility, syntax, basket, sort, animation, minute history and index checks",flush=True)
        if not args.apply:
            print("Preflight only: no production changes");return
        check(active.resolve()/ "app"==app and live.resolve()==site and manifest.read_bytes()==original,"Release changed during check")
        check(not any(f.is_symlink() for f in site.rglob("*")),"Unexpected symlink within current website")
        total=sum(f.stat().st_size for f in site.rglob("*") if f.is_file())
        check(shutil.disk_usage(web).free>total+256*1024**2,"Insufficient space for website checkpoint")
        backup=Path(tempfile.mkdtemp(dir=base,prefix="compact-home-backup-"))
        for name,data in source.items(): (backup/name).write_bytes(data)
        (backup/"v2-release.json").write_bytes(original)
        priorrec=webrec.read_bytes() if webrec.exists() else None
        priorpub=published.read_bytes() if published.exists() else None
        if priorrec is not None: (backup/"web.json").write_bytes(priorrec)
        if priorpub is not None: (backup/"published.json").write_bytes(priorpub)
        (backup/"previous-site.txt").write_text(str(site)+"\n")
        candidate=Path(tempfile.mkdtemp(dir=web,prefix="release-tmv2-"))
        switched=False;restart_attempted=False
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
            # The whole current site is preserved except the verified heading script.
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
            restart_attempted=True
            subprocess.run(["sudo","systemctl","restart","trinity-quotes.service"],check=True)
            import time,socket
            for _ in range(15):
                try:
                    with socket.create_connection(("127.0.0.1",8765),timeout=1):break
                except OSError:time.sleep(1)
            else:raise RuntimeError("Quote service failed to listen")
            subprocess.run(["systemctl","is-active","--quiet","trinity-quotes.service"],check=True)
        except BaseException:
            if switched: switch(live,site)
            for name,data in source.items(): atomic(app/name,data)
            atomic(manifest,original)
            for path,data in [(webrec,priorrec),(published,priorpub)]:
                if data is None: path.unlink(missing_ok=True)
                else: atomic(path,data,0o600)
            shutil.rmtree(candidate)
            if restart_attempted:subprocess.run(["sudo","systemctl","restart","trinity-quotes.service"],check=True)
            raise
        print("SUCCESS: Compact Trinity Home published; quote service healthy. No portfolio DB writes.",flush=True)
        print("Previous site:",site);print("Source backup:",backup)
        print("Refresh browser; confirm actual UI and missing-quote behavior.")
if __name__=="__main__":main()
