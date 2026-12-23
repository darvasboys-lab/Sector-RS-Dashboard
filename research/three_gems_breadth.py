"""Standalone research replay. Run with -B from Trinity's private app directory.
No network calls, refresh, writes, account data access, or broker interaction.
"""
import sys, math, hashlib, json, gc, zipfile
from pathlib import Path
import numpy as np
import pandas as pd
sys.path.insert(0, str(Path.cwd()))
import trinity_v2_feed as v2
from eligible_breadth import read_eligible,calculate
from recommendation_journal import read_js, macro_snapshot
from strategy_g_panel import explain_ranked
from top_one_ema20_research import dashboard_rank
from sector_catchup import build

END='2026-12-22'
LABELS=['Base','A45','B50','C55','D60','E65','Fup','Grec']

def require(ok,message):
    if not ok:raise ValueError(message)

def gates(b,prev):
    rising=b>prev
    return [True,*[b>=t for t in (45,50,55,60,65)],rising,b>=65 or (prev<35 and rising)]

def reconstruct(end=END):
    cache=pd.read_pickle('prices_hlc.pkl')
    cache={k:v.sort_index().loc[:end] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
    close=cache['close']
    require(close.index.is_unique and close.columns.is_unique,'Duplicate prices')
    start=pd.Timestamp(end)-pd.DateOffset(years=6)
    require(close.index[-1]==pd.Timestamp(end) and (close.index<=start).sum()>=252,'Missing end date or warmup')
    names,asof=read_eligible()
    eligible=set(names)
    ref=read_js('eligible_breadth_data.js','ELIGIBLE_BREADTH_DATA')
    if end==END and (asof!='2026-12-21' or len(names)!=885 or not ref or ref['latest_cache_date']!=end):
        pack=Path('trinity_data_vault')/end[:4]/end[5:7]/(end+'.zip')
        with zipfile.ZipFile(pack) as z:
            key='eligible_breadth_data.js'
            buf=z.read(key)
            m=json.loads(z.read('manifest.json'))
            require(m['date']==end and hashlib.sha256(buf).hexdigest()==m['sha256'][key],'Archive integrity failure')
            ref=json.loads(buf.decode('utf-8-sig').split('=',1)[1].strip().rstrip(';'))
        names=ref['symbols'];eligible=set(names);asof=ref['asof']
        print('Using sealed eligibility and breadth from',end)
    require(ref and set(ref['symbols'])==eligible and ref['asof']==asof,'Eligibility mismatch')
    if end==END:
        require(asof=='2026-12-21' and len(names)==885,'Eligibility roster changed. Use the archived study snapshot.')
    raw=calculate(close,names)
    dates=close.index[close.index>start].strftime('%Y-%m-%d').tolist()
    if end==END:require(len(dates)==1482 and abs(raw[end][0]-33.701)<.0002,'Original study window mismatch')
    prev=close.index[close.index<=start][-1].strftime('%Y-%m-%d')
    filt={}
    for d in dates:
        require(d in raw and d in ref['rows'] and prev in raw,'Missing breadth '+d)
        require(np.allclose(np.array(raw[d],float),np.array(ref['rows'][d],float),rtol=0,atol=.00011,equal_nan=True),'Breadth mismatch '+d)
        filt[d]=gates(raw[d][0],raw[prev][0])
        prev=d
    print('Universe',len(names),'as of',asof,'| verified daily scores',len(dates),flush=True)
    mapping=pd.read_csv('sectors.csv')
    mapping=dict(zip(mapping.Symbol.str.strip().str.upper(),mapping.Sector.str.strip()))
    macro=read_js('macro_data.js','MACRO_DATA')
    require(macro and macro.get('series'),'Missing macro series')
    print('Rebuilding full Strategy G scanner, then applying V2 ranking. This may take several minutes.',flush=True)
    radar=build(cache,mapping,eligible,asof,snapshot_limit=len(dates))
    c=close.loc[:,close.columns.intersection(names)]
    high=cache['high'].reindex_like(c);low=cache['low'].reindex_like(c)
    c=c.where(np.isfinite(c)&(c>0)&np.isfinite(high)&np.isfinite(low)&(high>=c)&(low<=c)&(low>0))
    prices=np.stack([x.iloc[-len(dates):].to_numpy() for x in
        (c,c.ewm(span=20,adjust=False,min_periods=20).mean(),c.ewm(span=30,adjust=False,min_periods=30).mean())],axis=-1)
    syms=c.columns.tolist()
    del cache,close,high,low,c
    gc.collect()
    rec={};mdays=0;eligible_days=0
    for i,d in enumerate(dates):
        snap=radar['dates'].pop(d)
        ms=macro_snapshot(d,macro)
        mdays+=bool(ms)
        ranked=dashboard_rank(snap['rows'],ms,eligible)
        ordered=v2.ranked([explain_ranked(r,ms,j) for j,r in enumerate(ranked,1)])
        ix=np.flatnonzero(np.isfinite(prices[i]).all(axis=1)&(prices[i]>0).all(axis=1))
        marks={syms[j]:tuple(prices[i,j].tolist()) for j in ix}
        choices=[dict(symbol=r['symbol'],sector=r['sector']) for r in ordered if r['symbol'] in marks]
        require(len({x['symbol'] for x in choices})==len(choices),'Duplicate candidate '+d)
        eligible_days+=bool(choices)
        rec[d]=dict(marks=marks,ranked=choices)
    require(eligible_days>0,'No V2 candidates')
    if end==END:require(mdays>0,'No lagged macro coverage')
    print('Candidate days',eligible_days,'| sessions with prior macro inputs',mdays)
    # Compare the exact launch-period prefix wherever a sealed record is available.
    archived=exact=0
    for d in dates:
        path=Path('trinity_v2_signals')/(d+'.json')
        if path.is_file():
            sealed=json.loads(path.read_text())
            archived+=1
            exact+=([r['symbol'] for r in rec[d]['ranked'][:3]]==[r['symbol'] for r in sealed['ranked'][:3]])
    print('Top-three ranking matches vs sealed V2 sessions:',exact,'of',archived,'(current eligibility replay)')
    return rec,dates,filt

def shadow(rec,dates):
    """Audit the official replay. If a fill is missing, cancel buys, delay sells,
    and carry last known values only for valuation for at most five sessions."""
    cash=100.;pos={};pending=[];exits=[];rows=[];until=-1;loss=0
    trades={};skips=stale=0;maxloss=run=0;triggers=0;half=v2.COST/2
    for i,d in enumerate(dates):
        marks=rec[d]['marks']
        if i:cash*=math.exp(math.log1p(v2.CASH)*(pd.Timestamp(d)-pd.Timestamp(dates[i-1])).days/365.2425)
        deferred=[]
        for s in exits:
            if s not in marks:
                deferred.append(s);continue
            p=pos.pop(s)
            net=p['units']*marks[s][0]*(1-half)
            cash+=net;trades[p['key']]=net/p['paid']-1
            run=run+1 if net<p['paid'] else 0;maxloss=max(maxloss,run)
            loss=loss+1 if net<p['paid'] else 0
            if loss>=5:loss=0;until=i+10;triggers+=1
        exits=deferred
        for s,sector,amount in pending:
            if s not in marks:skips+=1;continue
            paid=min(amount,cash)
            if paid<=0:continue
            v=marks[s][0]
            pos[s]=dict(entry=v,sector=sector,units=paid/(v*(1+half)),slow=False,paid=paid,key=(d,s),last=i,value=v)
            cash-=paid
        for s,p in pos.items():
            if s not in marks:
                stale+=1
                require(i-p['last']<=5 and i!=len(dates)-1,'Unresolved held price gap '+d+' '+s)
                continue
            v,a,b=marks[s];p['last']=i;p['value']=v
            p['slow']|=v>=p['entry']*(1+v2.TRIGGER)
            if v<(b if p['slow'] else a):exits.append(s)
        equity=cash+sum(p['units']*p['value']*(1-half) for p in pos.values())
        require(cash>=-1e-8 and len(pos)<=3 and equity>0,'Invalid portfolio state')
        rows.append([d,equity,sorted(pos),cash])
        sectors={p['sector'] for p in pos.values()}
        reserved=cash;pending=[]
        for x in rec[d]['ranked']:
            if len(pos)+len(pending)>=3 or reserved<=1e-9:break
            s=x['symbol'];sector=x['sector']
            if s in pos or sector in sectors or s not in marks:continue
            amount=min(reserved,equity*(1/6 if i<until else 1/3))
            pending.append((s,sector,amount));sectors.add(sector);reserved-=amount
    entries=set(trades)|{p['key'] for p in pos.values()}
    return rows,trades,entries,maxloss,skips,stale,triggers

def evaluate(rec,dates,filt,k):
    records={d:{'marks':rec[d]['marks'],'ranked':rec[d]['ranked'] if filt[d][k] else []} for d in dates}
    official,issue=v2.replay(records,dates)
    audit,trades,entries,loss,skips,stale,triggers=shadow(records,dates)
    for a,b in zip(official,audit):
        require(a[0]==b[0] and a[2]==b[2] and abs(a[1]-b[1])<1e-7 and abs(a[3]-b[3])<1e-7,'V2 parity failed '+a[0])
    if issue:
        require((skips+stale)>0 and 'Missing verified held/fill marks' in issue,issue)
        print('GAP FALLBACK',LABELS[k],issue,'| cancelled buys',skips,'| stale holding-days',stale)
    else:require(len(official)==len(dates) and skips+stale==0,'Replay length mismatch')
    rows=audit if issue else official
    eq=np.array([r[1] for r in rows]);cash=np.array([r[3] for r in rows])
    years=(pd.Timestamp(dates[-1])-pd.Timestamp(dates[0])).days/365.2425
    r=np.array(list(trades.values()))
    return dict(cagr=100*((eq[-1]/100)**(1/years)-1),dd=100*(eq/np.maximum.accumulate(eq)-1).min(),
                win=100*(r>0).mean() if len(r) else np.nan,util=100*np.mean(1-cash/eq),trades=trades,
                entries=entries,loss=loss,eq=eq,triggers=triggers,issue=bool(issue))

def compare(rec,dates,filt,details=False):
    print('\n',dates[0],'to',dates[-1],len(dates),'sessions | start flat')
    results=[evaluate(rec,dates,filt,k) for k in range(8)]
    base=results[0]['trades']
    print('Rule    CAGR%    DD%   Win%  Loss  Used% Closed MissW AvoidL Other Trig')
    for label,z in zip(LABELS,results):
        missed=set(base)-z['entries']
        win=sum(base[x]>0 for x in missed);lost=sum(base[x]<0 for x in missed)
        other=len(z['entries']-results[0]['entries'])
        print('%-6s %6.2f %6.2f %6.1f %4d %6.1f %6d %5d %5d %5d %4d'%(label,z['cagr'],z['dd'],z['win'],z['loss'],z['util'],len(z['trades']),win,lost,other,z['triggers']))
    if details:
        print('Annual returns % on continuous equity (first and last years partial)')
        print('Year   '+' '.join('%7s'%l for l in LABELS))
        for y in sorted(set(d[:4] for d in dates)):
            ix=[i for i,d in enumerate(dates) if d.startswith(y)]
            print(y,' ',' '.join('%7.2f'%(100*(z['eq'][ix[-1]]/z['eq'][max(ix[0]-1,0)]-1)) for z in results))
        print('Breadth gate open days:',dict(zip(LABELS,np.sum([filt[d] for d in dates],axis=0).tolist())))
    return any(z['issue'] for z in results)

def main():
    require(hashlib.sha256(Path(v2.__file__).read_bytes()).hexdigest()=='7ed54a1b63be053ccfb7e5c6983a6cdd65d669cd0d253681d8ce483d880f643a','Check changed V2 engine before replay')
    require((v2.COST,v2.CASH,v2.TRIGGER)==(.005,.06,.075),'Unexpected V2 parameters')
    print('THREE GEMS V2 | RESEARCH ONLY | next-close entries and exits; 0.50% round trip; idle cash 6% annual')
    rec,dates,filt=reconstruct()
    gap=compare(rec,dates,filt,True)
    cut=str((pd.Timestamp(END)-pd.DateOffset(years=2)).date())
    for sub in ([d for d in dates if d<=cut],[d for d in dates if d>cut]):
        gap|=compare(rec,sub,filt)
    print('Base unfiltered; A-E min breadth; F daily rise; G >=65 OR daily rise from prior score <35.')
    print('Loss = longest losing trade streak. Used = average invested %. Trig = sizing reductions.')
    print('MissW/AvoidL: closed baseline winners/losers absent at same symbol and fill date. Other: extra entries vs base.')
    print('Current eligibility and sector map replay; not point-in-time. Later period already explored. No taxes or extra slippage.')
    print('GAP FALLBACK used; sensitivity only.' if gap else 'All 24 simulations matched official V2 replay on every session.')
    print('END THREE GEMS STUDY')

if __name__=='__main__':main()
