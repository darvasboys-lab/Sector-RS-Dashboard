#!/bin/bash
set -euo pipefail
gcloud compute ssh dbot0258@trinity-production --project=trinity-momentum --zone=asia-south1-a --tunnel-through-iap --command='bash -s' <<'REMOTE'
set -euo pipefail
cd "$HOME/Trinity"
.venv311/bin/python -Bu - <<'PY'
import hashlib,sys,os,io,json,shutil,zipfile,tarfile,tempfile,subprocess,math
from pathlib import Path
import pandas as pd,numpy as np
root=Path.cwd()
ref=root/'restore/Aman-PC-49b7cea/SectorRS'
folder=ref/'strategy_g_dynamic_sizing'
r=json.loads((folder/'report.json').read_text())
start,end=map(pd.Timestamp,r['period'])
expected=r['inputHashes']['validatedClose']
assert str(start.date())=='2020-12-07' and str(end.date())=='2026-12-07'
assert expected=='af5375714720af0b18233545adf5f962c443ec7f6b4e40d78d91dcb28c8429e9'
assert r['inputHashes']['rankedCandidates']=='55fffb3bc06363fd1bb4e8edfa76ad8e784ebfb35a39cfb6aada3834a0ad137e'
csv=pd.read_csv(folder/'original.csv')
saved=csv[(csv.rule=='loss5_10')&np.isclose(csv.costPct,.5)]
assert len(saved)==1 and int(saved.iloc[0].completedTrades)==239
print('Original target',r['period'],saved.iloc[0][['cagrPct','maxDrawdownPct','completedTrades','finalCapital']].to_dict())
print('Python',sys.version.split()[0],'pandas',pd.__version__,'numpy',np.__version__)
seen={};matches={};errors=[];counts=dict(zip=0,tar=0,cache=0)
def inspect(data,name):
    counts['cache']+=1
    key=hashlib.sha256(data).hexdigest()
    if key in seen:return
    cache=pd.read_pickle(io.BytesIO(data))
    c=cache['close'].sort_index().loc[:end]
    if end not in c.index or c.index[0]>start-pd.Timedelta(days=400):return
    h=cache['high'].reindex_like(c);l=cache['low'].reindex_like(c)
    v=c.where(np.isfinite(c)&(c>0)&np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0))
    digest=hashlib.sha256(pd.util.hash_pandas_object(v,index=True).values.tobytes()).hexdigest()
    seen[key]=digest
    print(name,v.shape,digest,'MATCH' if digest==expected else 'different')
    if digest==expected:
        p=tmp/key
        p.write_bytes(data);matches[key]=p
def member(name,size,read,depth):
    base=Path(name.split('!')[-1]).name
    if not (base.startswith('prices_hlc.pkl') or base.endswith('.zip')):return
    if size>650000000 or depth>3:raise ValueError('member size or nesting limit')
    data=read()
    if base.endswith('.zip'):scan_zip(io.BytesIO(data),name,depth+1)
    else:inspect(data,name)
def scan_zip(src,label,depth):
    with zipfile.ZipFile(src) as z:
        counts['zip']+=1
        for m in z.infolist():
            if m.is_dir():continue
            try:member(label+'!'+m.filename,m.file_size,lambda:z.read(m),depth)
            except Exception as e:errors.append((m.filename,str(e)[:120]))
os.umask(0o077)
with tempfile.TemporaryDirectory(dir=root/'operations') as td:
    tmp=Path(td)
    for p in sorted(root.rglob('*')):
        if p.is_symlink() or not p.is_file() or tmp in p.parents or any(s.startswith('.venv') for s in p.parts):continue
        name=str(p.relative_to(root))
        try:
            if p.name.startswith('prices_hlc.pkl'):member(name,p.stat().st_size,p.read_bytes,0)
            elif p.suffix=='.zip':scan_zip(p,name,0)
            elif p.name.endswith(('.tar.gz','.tgz','.tar')):
                counts['tar']+=1
                with tarfile.open(p) as t:
                    for m in t:
                        if m.isfile():
                            try:member(name+'!'+m.name,m.size,lambda:t.extractfile(m).read(),0)
                            except Exception as e:errors.append((m.name,str(e)[:120]))
        except Exception as e:errors.append((name,str(e)[:120]))
    print(counts,'unique usable caches',len(seen),'errors',len(errors),errors[:8])
    if not matches:sys.exit('UNRESOLVED: no original validated close match. No benchmark published.')
    for key,p in matches.items():
        app=tmp/'SectorRS'
        if app.exists():shutil.rmtree(app)
        shutil.copytree(ref,app)
        shutil.copyfile(p,app/'prices_hlc.pkl')
        (app/'trinity_equity_data.js').unlink(missing_ok=True)
        check="""import trinity_equity_export as x,sys,json
def trace(frame,event,arg):
    if frame.f_code is x.export.__code__ and event=='return' and 'result' in frame.f_locals:
        trades=int(frame.f_locals['result']['completedTrades'])
        print('Actual completed trades',trades)
        if trades!=239:raise ValueError('Trade count differs')
        open('verified-count','w').write(str(trades))
sys.setprofile(trace)
x.export()
"""
        status=subprocess.run([sys.executable,'-B','-c',check],cwd=app)
        if status.returncode or not (app/'verified-count').exists():continue
        curve=app/'trinity_equity_data.js'
        obj=json.loads(curve.read_text().split('=',1)[1].strip().rstrip(';'))
        assert obj['rows'][0][0]=='2020-12-07' and obj['rows'][-1][0]=='2026-12-07'
        dest=root/'operations'/('original-verified-'+key+'.js')
        curve.replace(dest)
        print('VERIFIED original only',dest)
        break
    else:sys.exit('Price match found, full original verification failed')
PY
REMOTE
