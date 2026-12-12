#!/usr/bin/env bash
set -euo pipefail
umask 077
repo=darvasboys-lab/Sector-RS-Dashboard
rev=0756d8c856caeef91aa1843b19d963e06260fbf7
base=49b7cea21f960413f7348f85f05a54bf382cb66a
test "$(gh api repos/$repo/commits/main --jq .sha)" = "$rev" || { echo 'main moved; review before deployment'; exit 1; }
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
mkdir old new
for f in rs_leadership.html strategy_g_panel.js trinity_{actual_portfolio.js,ema_monitor.js,free_quotes.js,free_quotes.py,fresh_recommendations.js,performance.css,performance.js}; do
  gh api -H 'Accept: application/vnd.github.raw+json' "repos/$repo/contents/$f?ref=$rev" > "new/$f"
  test -s "new/$f"
  if [[ $f != trinity_fresh_recommendations.js ]]; then
    gh api -H 'Accept: application/vnd.github.raw+json' "repos/$repo/contents/$f?ref=$base" > "old/$f"
  fi
done
for f in new/*.js; do node --check "$f"; done
cat > update.py <<'PY'
import sys,os,shutil,subprocess,time,json,tempfile
from pathlib import Path
root=Path.home()/'Trinity'
ops=root/'operations'
sys.path.insert(0,str(ops))
import trinity_deploy as d
guard=d.lock()
app=d.APP
prior=d.CURRENT.resolve(strict=True)
def check(ok,msg):
    if not ok: raise RuntimeError(msg)
def norm(p): return p.read_bytes().replace(b'\r\n',b'\n')
files=list(Path('new').iterdir())
check(len(files)==9,'Incomplete download')
for p in files:
    old=Path('old')/p.name
    live=app/p.name
    check(not live.is_symlink() and ((old.exists() and live.exists() and norm(live)==norm(old)) or (not old.exists() and not live.exists()) or (live.exists() and norm(live)==norm(p))), 'Review local changes in '+p.name)
def run(*args,**kw): subprocess.run(args,check=True,**kw)
run('sudo','nginx','-t')
run('systemctl','is-active','--quiet','trinity-refresh.timer')
backup=Path(tempfile.mkdtemp(dir=root,prefix='rollback-0756d8c-'))
print('Rollback copy',backup,flush=True)
shutil.copytree(app,backup/'SectorRS',symlinks=True)
shutil.copy2(d.SCRIPT,backup/d.SCRIPT.name)
(backup/'previous-release').write_text(str(prior))
script=d.SCRIPT.read_text()
marker='        js.write_text(raw)'
if '# HTTPS fresh recommendations' not in script:
    check(script.count(marker)==1,'Review deployment script')
    script=script.replace(marker,marker+'''
        # HTTPS fresh recommendations
        fresh = stage / "trinity_fresh_recommendations.js"
        if fresh.exists():
            content = fresh.read_text()
            require(content.count(old) == 1, "Unknown recommendations client")
            fresh.write_text(content.replace(old, 'location.origin==="' + ORIGIN + '"'))''')
ns=dict(vars(d))
exec(compile(script,str(d.SCRIPT),'exec'),ns)
def put(src,dest):
    tmp=dest.with_name('.'+dest.name+'.step18')
    shutil.copy2(src,tmp)
    tmp.replace(dest)
def restart():
    run('sudo','systemctl','restart','trinity-quotes.service')
    for _ in range(20):
        if subprocess.call(['curl','-fs','--max-time','2','-o','/dev/null','http://127.0.0.1:8765/api/vault/status'])==0:return
        time.sleep(1)
    raise RuntimeError('Quote service unavailable')
with tempfile.TemporaryDirectory(dir=ops) as tmp:
    candidate=Path(tmp)/'SectorRS'
    shutil.copytree(app,candidate,symlinks=True)
    for p in files: put(p,candidate/p.name)
    run(sys.executable,'-B','-m','unittest','discover','-q',cwd=candidate)
    date=d.verify_session(candidate)
    perf=d.read_data(candidate/'trinity_performance_data.js')
    check(perf.get('complete') and perf.get('date')==date and date>=d.read_data(prior/'dashboard_update_status.js')['target'],'Performance or session mismatch')
    stage=ns['create_release'](candidate)
    for name in ['trinity_free_quotes.js','trinity_fresh_recommendations.js']:
        check('location.origin==="https://34.180.32.26"' in (stage/name).read_text(),'Check HTTPS origin '+name)
    run('sudo','-u','www-data','test','-r',stage/'rs_leadership.html')
    Path('deploy.py').write_text(script)
    try:
        for p in files: put(p,app/p.name)
        put(Path('deploy.py'),d.SCRIPT)
        restart()
        d.publish(stage)
        for path in ['/','/api/free-quotes','/api/vault/update']:
            code=subprocess.check_output(['curl','-sS','--max-time','8','--resolve','34.180.32.26:443:127.0.0.1','-o','/dev/null','-w','%{http_code}',d.ORIGIN+path],text=True)
            check(code=='401','HTTPS authentication '+code)
        (ops/'deployed-main.sha').write_text('0756d8c856caeef91aa1843b19d963e06260fbf7\n')
    except BaseException:
        d.publish(prior)
        for p in files:
            saved=backup/'SectorRS'/p.name
            if saved.exists(): put(saved,app/p.name)
            else: (app/p.name).unlink(missing_ok=True)
        put(backup/d.SCRIPT.name,d.SCRIPT)
        restart()
        raise
print('Published 0756d8c',date,'HTTPS authentication passed')
PY
tar czf - old new update.py | gcloud compute ssh dbot0258@trinity-production --project=trinity-momentum --zone=asia-south1-a --tunnel-through-iap --command='set -eu; umask 077; work=$(mktemp -d); cd "$work"; tar xzf -; "$HOME/Trinity/.venv311/bin/python" -B update.py; cd "$HOME"; rm -rf "$work"' -- -T
