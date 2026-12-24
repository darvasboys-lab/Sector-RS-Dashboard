"""Trinity Momentum 2.0: isolated verified close feed and prospective model.
No broker orders, no original portfolio writes, no historical signal fabrication.
"""
import copy, json, math, os, sys
from pathlib import Path
import numpy as np
import pandas as pd
START='2026-12-14'
COST=.005
CASH=.06
TRIGGER=.075
ROOT=Path(__file__).resolve().parent
ARCHIVE=ROOT/'trinity_v2_signals'
OUT=ROOT/'trinity_v2_panel_data.js'
PERF=ROOT/'trinity_v2_performance_data.js'

def atomic(path,obj,prefix=''):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.tmp')
    tmp.write_text(prefix+json.dumps(obj,ensure_ascii=True,allow_nan=False)+(';' if prefix else ''),encoding='utf8')
    os.replace(tmp,path)

def good(v):return isinstance(v,(int,float,np.number)) and math.isfinite(v) and v>0

def ranked(rows):
    def one(r):
        r=copy.deepcopy(r);q=r['reason'];p=q['parts']
        raw=np.array([p['rs']/.25,p['peers']/.30,p['respect']/.25,p['stability']/.20],dtype=float)
        if not np.isfinite(raw).all() or not math.isfinite(p['macro']):raise ValueError('Invalid ranking factors')
        w=np.array([.40,.25,.20,.15]);v=raw*w
        q['parts']={'rs':float(v[0]),'peers':float(v[1]),'respect':float(v[2]),'stability':float(v[3]),'macro':p['macro']}
        r['priority']=float(np.clip(np.dot(w,raw)+p['macro'],0,100))
        return r
    def key(r):
        tier={'ready':0,'watch':2,'emerging':3,'independent':4}[r['state']]
        if r['state']=='emerging' and r.get('earlyPlan'):tier=1
        return tier,-r['priority'],-r['reason']['score'],-r['rs'],r['symbol']
    result=sorted(map(one,rows),key=key)
    for i,r in enumerate(result,1):r['rank']=i
    return result

def read_panel():
    return json.loads(OUT.read_text(encoding='utf8').split('=',1)[1].rstrip(';'))

def read_records():
    return {p.stem:json.loads(p.read_text(encoding='utf8')) for p in sorted(ARCHIVE.glob('*.json'))}

def metrics(rows):
    keys=('1d','3d','1w','1m','6m','since','inceptionCagr','yearReturn','yearCagr');m=dict.fromkeys(keys);m['annualizedProvisional']=True
    if not rows:return m
    d=pd.Timestamp(rows[-1][0]);start=pd.Timestamp(rows[0][0]);v=rows[-1][1]
    def pct(x):return 100*(v/x-1)
    def before(t):return next((r[1] for r in reversed(rows) if pd.Timestamp(r[0])<=t),None)
    def annual(x,days):
        if days<=0:return None
        try:
            y=100*math.expm1(math.log(v/x)*365.2425/days);return y if math.isfinite(y) else None
        except OverflowError:return None
    for k,n in [('1d',1),('3d',3)]:
        if len(rows)>n:m[k]=pct(rows[-1-n][1])
    for k,delta in [('1w',pd.DateOffset(days=7)),('1m',pd.DateOffset(months=1)),('6m',pd.DateOffset(months=6))]:
        x=before(d-delta)
        if x:m[k]=pct(x)
    m['since']=pct(100);days=(d-start).days;m['inceptionCagr']=annual(100,days);m['annualizedProvisional']=days<365
    y=pd.Timestamp(f'{d.year}-01-01');x=before(y-pd.Timedelta(days=1))
    if x:m['yearReturn']=pct(x);m['yearCagr']=annual(x,(d-y).days)
    return m

def replay(records,sessions,touched=None):
    """Immutable post-launch marks. Missing data stops model, never bridges it."""
    cash=100.;pos={};pending=[];exits=[];streak=0;until=-1;rows=[];last=None
    for i,d in enumerate(sessions):
        r=records.get(d)
        if not r:return rows,'Archived verified session missing: '+d
        marks=r['marks'];required=set(pos)|{s for s,_,_ in pending}
        if any(s not in marks or not all(map(good,marks[s])) for s in required):return rows,'Missing verified held/fill marks: '+d
        if last:cash*=math.exp(math.log1p(CASH)*(pd.Timestamp(d)-pd.Timestamp(last)).days/365.2425)
        last=d;sold=set()
        for s in list(exits):
            p=pos.pop(s);net=p['units']*marks[s][0]*(1-COST/2);cash+=net;sold.add(s);streak=streak+1 if net<p['paid'] else 0
            if streak>=5:until=i+10;streak=0
        exits=[]
        for s,sector,budget in pending:
            if s in pos or sector in {p['sector'] for p in pos.values()} or len(pos)>=3:raise ValueError('Pending allocation collision')
            budget=min(cash,budget);v=marks[s][0]
            if budget>0:pos[s]=dict(sector=sector,paid=budget,units=budget/(v*(1+COST/2)),entry=v,slow=False);cash-=budget
        pending=[]
        if touched is not None:touched.update(pos)
        for s,p in pos.items():
            v,e20,e30=marks[s];p['slow']=p['slow'] or v>=p['entry']*(1+TRIGGER)
            if v<(e30 if p['slow'] else e20):exits.append(s)
        equity=cash+sum(p['units']*marks[s][0]*(1-COST/2) for s,p in pos.items());rows.append([d,equity,sorted(pos),cash])
        sectors={p['sector'] for p in pos.values()};reserved=cash
        for x in r['ranked']:
            if len(pos)+len(pending)>=3 or reserved<=1e-9:break
            s,sector=x['symbol'],x['sector']
            if s in pos or sector in sectors or s not in marks:continue
            budget=min(equity*(1/6 if i<until else 1/3),reserved);pending.append((s,sector,budget));sectors.add(sector);reserved-=budget
            if touched is not None:touched.add(s)
    return rows,''

def publish_model(records,sessions,target,issue=''):
    rows,why=replay(records,sessions) if sessions else ([], 'Awaiting first verified close on or after '+START)
    data=dict(version=1,start=sessions[0] if sessions else START,yearStart='2027-01-01',date=rows[-1][0] if rows else None,target=target,complete=bool(rows and rows[-1][0]==target and not why and not issue),reason=why or issue,costPct=.5,cashRatePct=6,rows=rows,metrics=metrics(rows),inceptionSource='Prospective verified V2 snapshots only')
    atomic(PERF,data,'window.TRINITY_PERFORMANCE_DATA=')

def legacy_purchase_history(root,cache,panel):
    # Dec 11 was the sole completed session before the Dec 14 V2 launch
    # relevant to this migration. Never add it to the prospective model.
    import io, zipfile, hashlib
    date="2026-12-11"
    if panel.get("date","")<"2026-12-14":return None
    archive=root/"trinity_data_vault/2026/12/2026-12-11.zip"
    try:
        with zipfile.ZipFile(archive) as z:
            m=json.loads(z.read("manifest.json"))
            if m["date"]!=date or set(z.namelist())!=set(m["sha256"])|{"manifest.json"}:return None
            if any(hashlib.sha256(z.read(n)).hexdigest()!=h for n,h in m["sha256"].items()):return None
            original=json.loads(z.read("strategy_panel.json"))
            if original.get("date")!=date or original.get("verified") is not True or any(original.get(k) for k in ("retained","preview","adjustedSymbols")):return None
            stocks=pd.read_csv(io.BytesIO(z.read("stocks.csv")),index_col="symbol")
        if not stocks.index.is_unique or not {"close","ema20","fresh"}.issubset(stocks.columns):return None
        marks={}
        c=cache["close"];t=pd.Timestamp(date)
        for symbol,p in original["prices"].items():
            if p.get("fresh") is not True or symbol not in stocks.index or symbol not in c or t not in c.index:continue
            row=stocks.loc[symbol]
            if str(row["fresh"]).lower()!="true":continue
            values=[float(row[k]) for k in ("close","ema20")]
            if not all(map(good,values)) or not good(c.at[t,symbol]):continue
            v=row.get("ema30");values.append(float(v) if good(v) else None)
            if not math.isclose(values[0],p.get("close",0),rel_tol=1e-6) or not math.isclose(values[1],p.get("ema20",0),rel_tol=1e-6):continue
            if not math.isclose(values[0],float(c.at[t,symbol]),rel_tol=1e-6):continue
            marks[symbol]=values
        return dict(date=date,marks=marks,source="checksum-verified point-in-time vault") if marks else None
    except (OSError,ValueError,KeyError,TypeError,zipfile.BadZipFile):
        return None

def quarantine_unranked(records,adjusted,ranked,sessions=None):
    if not records:return []
    used={r["symbol"] for r in ranked}
    seq=sessions if sessions is not None else sorted(records)
    touched=set()
    _,why=replay(records,seq,touched=touched)
    if why:used.update(r["symbol"] for record in records.values() for r in record["ranked"])
    else:used.update(touched)
    return sorted(set(adjusted)-used)

def update(cache,panel):
    if not panel.get('verified') or panel.get('retained') or panel.get('preview'):
        try:old=read_panel();old['retained']=True;old['refreshIssue']=panel.get('refreshIssue',panel.get('reason','Refresh incomplete'))
        except (OSError,ValueError,KeyError):old=dict(version=1,verified=False,ranked=[],prices={},reason='Awaiting verified completed session')
        atomic(OUT,old,'window.STRATEGY_G_PANEL_DATA=');return old
    d=panel['date'];data=copy.deepcopy(panel);data['ranked']=ranked(panel['ranked']);data['strategy']='trinity-v2-rs40-ema30-075';data['prelaunch']=d<START
    c=cache['close'].sort_index().loc[:d];h=cache['high'].reindex_like(c);l=cache['low'].reindex_like(c)
    c=c.where(np.isfinite(c)&(c>0)&np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0))
    e30=c.ewm(span=30,adjust=False,min_periods=30).mean();marks={}
    for s,p in data['prices'].items():
        v=float(e30[s].iloc[-1]) if s in e30 else float('nan')
        p['ema30']=v if good(v) else None
        if p.get('fresh') and all(good(p.get(k)) for k in ('close','ema20','ema30')):marks[s]=[p['close'],p['ema20'],p['ema30']]
        else:p['fresh']=False
    data['ranked']=[r for r in data['ranked'] if r['symbol'] in marks]
    for i,r in enumerate(data['ranked'],1):r['rank']=i
    records=read_records();issue=''
    if d>=START:
        record=dict(date=d,eligibilityAsOf=panel.get('eligibilityAsOf'),ranked=[{k:r[k] for k in ('symbol','sector','priority')} for r in data['ranked']],marks=marks)
        if d not in records:atomic(ARCHIVE/(d+'.json'),record);records[d]=record
        elif records[d]!=record:issue='Previously sealed daily snapshot differs; investigate revised data before using signals.'
    sessions=[str(t.date()) for t in c.index if records and min(records)<=str(t.date())<=d]
    history={};adjusted=set()
    for dt in sessions:
        for s,values in records.get(dt,{}).get('marks',{}).items():
            t=pd.Timestamp(dt)
            # A revised split/adjustment can invalidate cross-day comparisons.
            if s not in c or t not in c.index or not good(c.at[t,s]) or not math.isclose(c.at[t,s],values[0],rel_tol=1e-6,abs_tol=1e-6):adjusted.add(s)
            history.setdefault(s,[]).append([dt,*values])
    data.update(history=history,sessions=sessions,adjustedSymbols=sorted(adjusted),reason='Verified close · independent Trinity Momentum 2.0 ranking')
    data['legacyPurchaseHistory']=legacy_purchase_history(ROOT,cache,data)
    if issue:data['retained']=True;data['refreshIssue']=issue
    quarantined=quarantine_unranked(records,adjusted,data["ranked"],sessions)
    data["quarantinedSymbols"]=quarantined
    if adjusted-set(quarantined): # Never replay a model exposed to a revised historical basis.
        issue=issue or 'Historical adjusted-price revision detected; model withheld for review.'
        data['adjustedSymbols']=sorted(adjusted)
        atomic(PERF,dict(version=1,date=None,target=d,complete=False,reason=issue,rows=[],metrics=metrics([])),'window.TRINITY_PERFORMANCE_DATA=')
    else:publish_model(records,sessions,d,issue)
    atomic(OUT,data,'window.STRATEGY_G_PANEL_DATA=');print('Trinity 2.0:',d,'ranked',len(data['ranked']),'prelaunch',data['prelaunch'],issue,flush=True);return data

def tests():
    def r(s,rs,peer):return dict(symbol=s,sector=s,state='ready',rs=rs,reason={'score':50,'parts':{'rs':rs*.25,'peers':peer*.30,'respect':12.5,'stability':10,'macro':0}})
    x=[r('A',90,10),r('B',55,60)];assert ranked(x)[0]['symbol']=='A';assert x[0]['reason']['parts']['rs']==22.5
    ds=['2026-12-14','2026-12-15','2026-12-16','2026-12-17','2026-12-18','2026-12-21'];v=[[100,99,95],[100,99,95],[108,105,98],[103,105,99],[97,105,99],[96,104,98]]
    rec={d:{'ranked':[{'symbol':'A','sector':'X'}],'marks':{'A':p}} for d,p in zip(ds,v)}
    rows,why=replay(rec,ds);assert not why and rows[3][2]==['A'] and rows[4][2]==['A'] and not rows[5][2]
    del rec[ds[3]];rows,why=replay(rec,ds);assert len(rows)==3 and 'missing' in why.lower()
    q_ds=['2026-12-14','2026-12-15','2026-12-16']
    q_m={'S1':[100,95,90],'S2':[100,95,90],'S3':[100,95,90],'BOSCHLTD':[58000,55000,54000],'GAIL':[200,190,185]}
    q_r1=[{'symbol':'S1','sector':'A'},{'symbol':'S2','sector':'B'},{'symbol':'S3','sector':'C'},{'symbol':'BOSCHLTD','sector':'D'}]
    q_rt=[{'symbol':'S1','sector':'A'},{'symbol':'S2','sector':'B'},{'symbol':'S3','sector':'C'}]
    q_rec={'2026-12-14':{'ranked':q_r1,'marks':q_m},'2026-12-15':{'ranked':q_r1,'marks':q_m},'2026-12-16':{'ranked':q_rt,'marks':q_m}}
    assert quarantine_unranked(q_rec,{'BOSCHLTD','GAIL'},q_rt,q_ds)==['BOSCHLTD','GAIL']
    assert quarantine_unranked(q_rec,{'S1','BOSCHLTD'},q_rt,q_ds)==['BOSCHLTD']
    assert quarantine_unranked(q_rec,{'BOSCHLTD'},[{'symbol':'BOSCHLTD','sector':'D'}],q_ds)==[]
    assert quarantine_unranked({k:v for k,v in q_rec.items() if k!='2026-12-15'},{'BOSCHLTD','GAIL'},q_rt,q_ds)==['GAIL']
    print('PASS: exact score weight mapping, no mutation, winner extension, next-close sale, missing-session stop, unheld quarantine.')

if __name__=='__main__':
    if '--test' in sys.argv:tests()
    else:
        os.chdir(ROOT)
        from recommendation_journal import read_js
        update(pd.read_pickle('prices_hlc.pkl'),read_js('strategy_g_panel_data.js','STRATEGY_G_PANEL_DATA'))
