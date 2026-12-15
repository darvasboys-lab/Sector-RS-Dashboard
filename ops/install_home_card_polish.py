"""Presentation-only Home card polish. Preserve current published data and local assets."""
import argparse,fcntl,hashlib,json,os,re,shutil,stat,subprocess,tempfile
from pathlib import Path

BASE=Path.home()/"Trinity/v2"
WEB=Path("/var/www/trinity-live")
LIVE=WEB/"current"
MARK="TRINITY_HOME_CARD_POLISH_V1"
FILES=("trinity_v2_strategy_g_panel.js","trinity_v2_free_quotes.js","trinity_v2_fresh_recommendations.js","price_chart.js")
CSS=r'''
/* TRINITY_HOME_CARD_POLISH_V1 */
#strategyGPanel .sg-top>.sg-mini-entry-gain{display:none}
@media(max-width:900px){
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top{grid-template-columns:minmax(0,1fr) auto;column-gap:8px;row-gap:2px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-name{grid-column:1;grid-row:1/3;align-self:center}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-mobile-cmp{grid-column:2;grid-row:1;align-self:center;justify-content:flex-end}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-mini-entry-gain{display:block;grid-column:2;grid-row:2;justify-self:end;align-self:start;text-align:right;font-size:11px;line-height:1.3;font-weight:600}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-sector-name{padding-right:0}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-expand-toggle:not(:focus-visible){position:absolute!important;width:1px!important;height:1px!important;min-width:0!important;min-height:0!important;padding:0!important;margin:-1px!important;overflow:hidden!important;clip-path:inset(50%)!important;white-space:nowrap!important;border:0!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-expand-toggle::after{content:none!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-expand-toggle:focus-visible{position:static!important;width:100%!important;height:auto!important;min-height:28px!important;font-size:11px!important;outline:2px solid #638779}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-mini-status.sg-mini-hold{background:#edf0ee;color:#58655e;border:1px solid #dfe4e0}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-mini-status.sg-mini-winner{background:#dcefe2;color:#226347;border:1px solid #c9e2d0}
}
'''

def require(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(data):return hashlib.sha256(data).hexdigest()
def read(p):return p.read_bytes()
def replace(s,a,b):
    require(s.count(a)==1,"Unexpected source anchor: "+a[:110])
    return s.replace(a,b,1)
def transform(name,raw):
    s=raw.decode("utf-8")
    if name=="trinity_v2_strategy_g_panel.js":
        require(MARK not in s,"Card polish already installed")
        require("sg-mini-winner" in s and "card.dataset.entryCloseGain" in s,"Install active EMA and verified entry gain cards first")
        s=replace(s,"group.prepend(g);",'card.querySelector(".sg-top")?.append(g);')
        s=replace(s,'const money=v=>Number.isFinite(v)?"₹"+v.toFixed(2):"—";','const money=v=>Number.isFinite(v)?v.toFixed(2):"—";')
        s=replace(s,'    document.head.append(style);','    style.textContent+='+json.dumps(CSS,ensure_ascii=False)+';\n    document.head.append(style);')
        s=replace(s,'if(compactHome()&&held){card.querySelector(".sg-expand-toggle")?.click();return;}','if(compactHome()&&held){card.querySelector(".sg-expand-toggle")?.click();return;}') # Verify existing tap behavior.
        s=replace(s,'if(held&&r){\n          // Retain','if(held&&r){\n          // Retain')
        # Only per-share averages lose the currency prefix; preserve units on
        # purchase cost, portfolio value, and P&L amounts.
        s=replace(s,'actualMoney(held.basis/100/held.quantity)','actualMoney(held.basis/100/held.quantity).replace("₹","")')
        s=replace(s,'actualMoney(actual.average)','actualMoney(actual.average).replace("₹","")')
        s=replace(s,'actualMoney(t.average)','actualMoney(t.average).replace("₹","")')
    elif name=="trinity_v2_free_quotes.js":
        for a,b in [('+" ₹"+money(result.ema)','+" "+money(result.ema)'),('"₹"+money(projected.ema)','money(projected.ema)'),('"CMP ₹"+money(q.price)','"CMP "+money(q.price)'),('"₹"+money(q.price)','money(q.price)')]:
            s=replace(s,a,b)
    elif name=="trinity_v2_fresh_recommendations.js":
        s=replace(s,'?"₹"+v.toLocaleString','?v.toLocaleString')
    elif name=="price_chart.js":
        for a in ("Close ₹","10 EMA ₹","20 EMA ₹","Darvas top ₹"):
            s=replace(s,a,a[:-1].rstrip()+" ")
    else:raise RuntimeError("Unexpected asset")
    return s.encode()

def atomic(p,data):
    mode=stat.S_IMODE(p.stat().st_mode)
    fd,tmp=tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),mode);f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def switch(dest):
    with tempfile.TemporaryDirectory(dir=WEB) as td:
        link=Path(td)/"pointer";link.symlink_to(dest);os.replace(link,LIVE)
def hashes(root):
    return {str(p.relative_to(root)):sha(read(p)) for p in sorted(root.rglob("*")) if p.is_file()}
def main():
    p=argparse.ArgumentParser();p.add_argument("--apply",action="store_true");args=p.parse_args()
    os.umask(0o077)
    os.environ["PATH"]=str(BASE/"bin")+os.pathsep+os.environ.get("PATH","")
    app=(BASE/"current/app").resolve();site=LIVE.resolve()
    require((BASE/"current").is_symlink() and LIVE.is_symlink() and app.is_relative_to(BASE.resolve()) and site.parent==WEB and site.name.startswith("release-tmv2-"),"Unexpected active paths")
    manifest=app/"ops/v2-release.json";webrec=app.parent/"web.json";published=app.parent/"published.json"
    with (BASE/"release.lock").open("a") as lock,tempfile.TemporaryDirectory(dir=BASE) as td:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(subprocess.run(["systemctl","is-active","--quiet","trinity-refresh.service"]).returncode!=0,"Refresh running; no changes")
        orig=read(manifest);meta=json.loads(orig);recraw=read(webrec);rec=json.loads(recraw);pubraw=read(published);records=json.loads(pubraw)
        for n,h in meta["files"].items():
            path=app/n;require(path.resolve().is_relative_to(app) and not path.is_symlink() and sha(read(path))==h,"Source integrity mismatch: "+n)
        require(rec["site"]==str(site),"Website release pointer mismatch")
        require(not any(f.is_symlink() for f in site.rglob("*")),"Unexpected public symlink")
        require(hashes(site)==rec["files"],"Live website manifest mismatch")
        src={n:read(app/n) for n in FILES};web={n:read(site/n) for n in FILES}
        require(all(n in meta["files"] for n in FILES),"Untracked UI asset")
        if MARK.encode() in src[FILES[0]]:
            require(MARK.encode() in web[FILES[0]],"Partial UI install")
            print("Already installed");return
        # Preserve intentional source-vs-public differences such as the
        # HTTPS origin and already installed live quote enhancements.
        updated={n:transform(n,b) for n,b in src.items()}
        public={n:transform(n,b) for n,b in web.items()}
        for prefix,items in [("source",updated),("web",public)]:
            for n,b in items.items():
                f=Path(td)/(prefix+"-"+n);f.write_bytes(b)
                subprocess.run(["node","--check",str(f)],check=True)
        print("PASS: source and web integrity; existing entry and EMA logic retained; eight JS syntax checks",flush=True)
        if not args.apply:return
        size=sum(f.stat().st_size for f in site.rglob("*") if f.is_file())
        require(shutil.disk_usage(WEB).free>size+64*1024**2,"Insufficient space for staged website")
        backup=Path(tempfile.mkdtemp(dir=BASE,prefix="home-card-polish-backup-"))
        for n,b in src.items():(backup/n).write_bytes(b)
        (backup/"v2-release.json").write_bytes(orig);(backup/"web.json").write_bytes(recraw);(backup/"published.json").write_bytes(pubraw)
        (backup/"previous-site.txt").write_text(str(site))
        candidate=Path(tempfile.mkdtemp(dir=WEB,prefix="release-tmv2-"));switched=False
        try:
            shutil.copytree(site,candidate,dirs_exist_ok=True)
            candidate.chmod(stat.S_IMODE(site.stat().st_mode))
            for n,b in public.items():atomic(candidate/n,b)
            newhash=hashes(candidate)
            require(set(newhash)==set(rec["files"]) and all(newhash[n]==h for n,h in rec["files"].items() if n not in FILES),"Unexpected public asset change")
            for n,b in updated.items():atomic(app/n,b);meta["files"][n]=sha(b)
            atomic(manifest,(json.dumps(meta,indent=2)+"\n").encode())
            py=Path.home()/"Trinity/.venv311/bin/python"
            subprocess.run([str(py),"-B",str(app/"ops/trinity_v2_release.py"),"verify"],check=True)
            rec.update(site=str(candidate),files=newhash)
            atomic(webrec,json.dumps(rec,sort_keys=True).encode())
            for n in (site.name,candidate.name):
                if n not in records:records.append(n)
            atomic(published,json.dumps(records).encode())
            switch(candidate);switched=True
            require(all(read(LIVE/n)==b for n,b in public.items()),"Live asset mismatch")
            print("SUCCESS: card polish published; backup:",backup)
            print("No Telegram, holdings, rankings, data feeds or Executor changes. Reload browser.")
        except BaseException:
            if switched:switch(site)
            for n,b in src.items():atomic(app/n,b)
            atomic(manifest,orig);atomic(webrec,recraw);atomic(published,pubraw)
            shutil.rmtree(candidate)
            raise
if __name__=="__main__":main()
