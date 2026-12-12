#!/bin/bash
set -euo pipefail
gcloud compute ssh dbot0258@trinity-production --project=trinity-momentum --zone=asia-south1-a --tunnel-through-iap --command='bash -s' <<'REMOTE'
set -euo pipefail
umask 077
cd "$HOME/Trinity/operations"
mkdir -p historical
cat > historical/run.py.new <<'PY'
import sys,os,json,shutil,tempfile,hashlib,math,datetime as dt
from pathlib import Path
out=Path(__file__).resolve().parent
sys.path.insert(0,str(out.parent))
import trinity_deploy as d
def need(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def annual(value,capital,days):
    return 100*((value/capital)**(365.2425/days)-1)
def main():
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work=Path(tmp)/'SectorRS'
        with d.lock():
            target=d.verify_session(d.APP)
            need(target==d.read_data(d.CURRENT/'dashboard_update_status.js')['target'],'Published date differs')
            shutil.copytree(d.APP,work)
        os.chdir(work)
        sys.path.insert(0,str(work))
        try: replay(work,target)
        finally: os.chdir(out)
def replay(work,target):
    import pandas as pd,numpy as np
    import trinity_equity_export as x
    from stock_eligibility import make_screen
    ref=d.ROOT/'restore/Aman-PC-49b7cea/SectorRS'
    folder=ref/'strategy_g_dynamic_sizing'
    report=json.loads((folder/'report.json').read_text())
    start,cut=map(pd.Timestamp,report['period'])
    end=pd.Timestamp(target)
    need(end>=cut,'Target before baseline')
    saved=pd.read_csv(folder/'original.csv')
    row=saved[(saved.rule=='loss5_10')&np.isclose(saved.costPct,.5)]
    need(len(row)==1 and str(row.iloc[0].validPair).lower()=='true','Original row invalid')
    row=row.iloc[0]
    print('Saved PC',row.filter(regex='cagrPct|maxDrawdownPct|completedTrades|costPct|finalCapital').to_dict())
    m=pd.read_csv(ref/'sectors.csv')
    mapping=dict(zip(m.Symbol.str.strip().str.upper(),m.Sector.str.strip()))
    asof=report['eligibilityAsOf']
    files=sorted(p for p in (ref/'eligibility_reports').glob('????-??-??.json') if p.stem<=asof)
    reports=[json.loads(p.read_text()) for p in files[-20:]]
    need(len(reports)==20 and reports[-1]['date']==asof,'Missing eligibility reports')
    screen=make_screen(reports,sorted(mapping))
    eligible={s for s,(cap,hits) in screen['items'].items() if cap is not None and np.isfinite(cap) and cap>=3000 and 0<=hits<=2}
    need(len(eligible)==report['eligibleCount'],'Eligibility mismatch')
    def valid(cache):
        c=cache['close'].sort_index().loc[:end]
        h=cache['high'].reindex_like(c);l=cache['low'].reindex_like(c)
        return c.where(np.isfinite(c)&(c>0)&np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0))
    def digest(c):
        return hashlib.sha256(pd.util.hash_pandas_object(c,index=True).values.tobytes()).hexdigest()
    cache=pd.read_pickle('prices_hlc.pkl')
    c=valid(cache)
    need(c.index.is_unique and c.index[-1]==end and start in c.index and cut in c.index,'Dates missing')
    expected=report['inputHashes']
    price=digest(c.loc[:cut])
    print('Current history',price,'expected',expected['validatedClose'])
    evidence={}
    for p in sorted(set(ref.glob('prices_hlc.pkl*'))|set(work.glob('prices_hlc.pkl*'))|set((out/'recovered').glob('prices_hlc.pkl*'))):
        if not p.is_file() or p.is_symlink():continue
        try:
            other=valid(pd.read_pickle(p)).loc[:cut]
            a=c.loc[:cut];b=other.reindex_like(a)
            diff=~(a.eq(b)|(a.isna()&b.isna()))
            h=digest(other)
            info=dict(hash=h,changed=int(diff.to_numpy().sum()),missing=int((a.isna()&b.notna()).to_numpy().sum()),first=str(diff.index[diff.any(axis=1)][0]) if diff.any().any() else None)
            print(p.parent.parent.name,p.name,info)
            evidence[str(p.relative_to(work)) if p.is_relative_to(work) else str(p)]=info
            if h==expected['validatedClose']:
                print('Original price match',p)
                if not (work/'prices_hlc.pkl.backup_exact').exists():shutil.copy2(p,work/'prices_hlc.pkl.backup_exact')
        except Exception as exc:print('Unreadable',p.name,str(exc)[:100])
    if any(i['hash']==expected['validatedClose'] for i in evidence.values()):
        try:
            with tempfile.TemporaryDirectory(dir=out) as tmp:
                exact=Path(tmp)/'SectorRS';shutil.copytree(ref,exact)
                shutil.copy2(work/'prices_hlc.pkl.backup_exact',exact/'prices_hlc.pkl.backup_exact')
                import subprocess
                subprocess.run([sys.executable,'-B','trinity_equity_export.py'],cwd=exact,check=True)
                shutil.copy2(exact/'trinity_equity_data.js',out/'verified-original.js')
        except Exception as exc:print('Original verification failed',exc)
    radar=x.build(cache,mapping,eligible,asof,snapshot_limit=None)
    macro=x.read_js('macro_data.js','MACRO_DATA')
    choices={}
    for t in c.loc[start:end].index:
        day=str(t.date());ms=x.macro_snapshot(day,macro)
        choices[day]=[dict(symbol=r['symbol'],sector=r['sector'],state=r['state'],priority=x.rotation_priority(r,x.macro_score(r['sector'],ms))) for r in x.dashboard_rank(radar['dates'][day]['rows'],ms,eligible)]
    ranks=hashlib.sha256(json.dumps({k:v for k,v in choices.items() if k<=str(cut.date())},sort_keys=True).encode()).hexdigest()
    print('Candidate history',ranks,'expected',expected['rankedCandidates'])
    ema=c.ewm(span=20,adjust=False,min_periods=20).mean()
    base=x.Engine(c,ema,start,end);base.episode=base.episode.astype(int,copy=False)
    engine=x.DynamicEngine(base,x.CAPITAL,np.full(len(base.days),np.nan))
    result=engine.run(base.compile(choices),.005,x.RULES['loss5_10'],trace=True)
    for k in ('missingHeldBars','missedEntryFills','delayedExitBars'):need(not result[k],k)
    vals=np.asarray(result['equity'],dtype=float)
    need(len(vals)==len(base.days) and np.isfinite(vals).all() and (vals>0).all(),'Invalid equity')
    dd=np.minimum.accumulate(100*(vals/np.maximum.accumulate(vals)-1))
    print("Engine statistics",{k:v for k,v in result.items() if isinstance(v,(int,float)) and any(t in k.lower() for t in ("cost","trade","fee"))})
    trades=result.get('trades',[])
    def exitdate(t):
        if isinstance(t,dict):return str(t.get('exitDate',''))[:10]
        return str(t[2])[:10]
    exits=[exitdate(t) for t in trades]
    counts=len(exits)==result.get('completedTrades') and all(t in choices for t in exits)
    rows=[]
    for i,t in enumerate(base.days):
        if t<cut:continue
        day=str(t.date())
        rows.append(dict(date=day,cagrPct=annual(float(vals[i]),x.CAPITAL,(t-start).days),maxDrawdownPct=float(dd[i]),finalCapital=float(vals[i]),completedTrades=sum(v<=day for v in exits) if counts else (int(result['completedTrades']) if t==end and 'completedTrades' in result else None)))
    for k in ('cagrPct','maxDrawdownPct','finalCapital'):need(math.isclose(rows[-1][k],result[k],abs_tol=1e-6),k+' disagrees with engine')
    same=price==expected['validatedClose'] and ranks==expected['rankedCandidates'] and all(math.isclose(rows[0][k],float(row[k]),rel_tol=1e-9,abs_tol=1e-7) for k in ('cagrPct','maxDrawdownPct','finalCapital'))
    label='Baseline matched' if same else 'RECONSTRUCTED - baseline differs'
    print(label,'fixed eligibility',asof,len(eligible),'cost 0.5% round trip')
    for r in rows[-10:]:print(r)
    payload=dict(status=label,start=str(start.date()),target=target,eligibility=asof,costPct=.5,validatedClose=price,rankedCandidates=ranks,expected=expected,cacheComparison=evidence,rows=rows,equity=list(zip(base.dates,vals.tolist())),engine=sha(work/'strategy_g_dynamic_sizing.py'),macro=sha(work/'macro_data.js'))
    data=json.dumps(payload,allow_nan=False,default=str)
    dest=out/(target+'-'+hashlib.sha256(data.encode()).hexdigest()[:16]+'.json')
    if not dest.exists():
        tmp=out/'pending.json';tmp.write_text(data);tmp.replace(dest)
    link=out/'latest.tmp';link.unlink(missing_ok=True);link.symlink_to(dest.name);link.replace(out/'latest.json')
    print('Saved',dest)
if __name__=='__main__':main()
PY
../.venv311/bin/python -m py_compile historical/run.py.new
mv historical/run.py.new historical/run.py
sudo tee /etc/systemd/system/trinity-history.service >/dev/null <<'UNIT'
[Unit]
Description=Trinity private fixed-start research replay
After=trinity-refresh.service
[Service]
Type=oneshot
User=dbot0258
WorkingDirectory=/home/dbot0258/Trinity/operations
ExecStart=/home/dbot0258/Trinity/.venv311/bin/python -Bu /home/dbot0258/Trinity/operations/historical/run.py
Nice=10
Environment=OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
TimeoutStartSec=2h
NoNewPrivileges=true
UMask=0077
UNIT
sudo systemctl daemon-reload
if sudo systemctl start trinity-history.service; then
 sudo mkdir -p /etc/systemd/system/trinity-refresh.service.d
 printf '[Unit]\nOnSuccess=trinity-history.service\n' | sudo tee /etc/systemd/system/trinity-refresh.service.d/history.conf >/dev/null
 sudo systemctl daemon-reload
 systemctl show trinity-refresh.service -p OnSuccess
fi
sudo journalctl -u trinity-history.service -n 32 --no-pager -o cat
REMOTE
