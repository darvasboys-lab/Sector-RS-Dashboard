"""Read-only paired RS robustness tests; no production writes."""
import argparse, hashlib, inspect, json, math, os, sys, time
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd

START="2020-12-07"
END="2026-12-11"
CAPITAL=3_000_000.
def require(test,msg):
    if not test:raise RuntimeError(msg)
def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def history(app,cache_path,subset=None):
    from sector_catchup import build
    from top_one_ema20_research import dashboard_rank
    from strategy_g_panel import explain_ranked
    from recommendation_journal import read_js,macro_snapshot
    from eligible_breadth import read_eligible
    import trinity_v2_feed as tm
    paths=[cache_path,app/"sectors.csv",app/"macro_data.js",app/"eligibility_data.js"]
    fingerprints={str(p):sha(p) for p in paths}
    code={n:sha(app/n) for n in ("sector_catchup.py","top_one_ema20_research.py","strategy_g_panel.py","recommendation_journal.py","trinity_v2_feed.py","eligible_breadth.py")}
    cache=pd.read_pickle(cache_path)
    raw=cache["close"].sort_index()
    require(raw.index.is_unique and raw.columns.is_unique,"Duplicate bars or symbols")
    require(pd.Timestamp(START) in raw.index and pd.Timestamp(END) in raw.index,"Exact historical start/end unavailable")
    require(raw.index.min()<=pd.Timestamp(START)-pd.Timedelta(days=400),"Insufficient pre-period warmup")
    sliced={k:v.loc[v.index<=pd.Timestamp(END)] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
    c=sliced["close"].sort_index();h=sliced["high"].reindex_like(c);l=sliced["low"].reindex_like(c)
    c=c.where(np.isfinite(c)&(c>0)&np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0))
    mapping_df=pd.read_csv("sectors.csv")
    mapping=dict(zip(mapping_df.Symbol.str.strip().str.upper(),mapping_df.Sector.str.strip()))
    allowed,asof=read_eligible();eligible=set(allowed)
    if subset is not None:eligible=eligible.intersection(subset)
    require(bool(eligible),"No eligible stocks")
    macro=read_js("macro_data.js","MACRO_DATA")
    print("Building historical candidates with installed scanner; inputs are read-only.",flush=True)
    radar=build(sliced,mapping,eligible,asof,snapshot_limit=None)
    days=c.loc[START:END].index
    sessions=[str(t.date()) for t in days]
    choices={};details={};symbols=set()
    for d in sessions:
        require(d in radar["dates"],"Missing historical scanner session "+d)
        ms=macro_snapshot(d,macro)
        rows=dashboard_rank(radar["dates"][d]["rows"],ms,eligible)
        ranked=tm.ranked([explain_ranked(r,ms,i) for i,r in enumerate(rows,1)])
        choices[d]=[{"symbol":r["symbol"],"sector":r["sector"]} for r in ranked]
        details[d]={r["symbol"]:r for r in ranked}
        symbols.update(r["symbol"] for r in ranked)
    del radar,cache,sliced,h,l,raw
    require(bool(symbols),"No historical candidates")
    names=sorted(symbols);c=c[names]
    e20=c.ewm(span=20,adjust=False,min_periods=20).mean().loc[days]
    e30=c.ewm(span=30,adjust=False,min_periods=30).mean().loc[days]
    arr=c.loc[days].to_numpy(float);a20=e20.to_numpy(float);a30=e30.to_numpy(float)
    valid=np.isfinite(arr)&np.isfinite(a20)&np.isfinite(a30)&(arr>0)&(a20>0)&(a30>0)
    records={};features={}
    for i,d in enumerate(sessions):
        marks={names[j]:[float(arr[i,j]),float(a20[i,j]),float(a30[i,j])] for j in np.flatnonzero(valid[i])}
        records[d]={"marks":marks,"ranked":[r for r in choices[d] if r["symbol"] in marks]}
        features[d]={"rank":details[d]}
    require(all(sha(p)==fingerprints[str(p)] for p in paths),"Input changed during read; retry with a frozen snapshot")
    require(all(sha(app/n)==h for n,h in code.items()),"Active research source changed during read")
    manifest=dict(period=[START,END],sessions=len(sessions),candidateSymbols=len(symbols),eligibleCount=len(eligible),eligibilityAsOf=asof,inputSHA256=fingerprints,sourceSHA256=code,
                  rankingSHA256=hashlib.sha256(json.dumps(choices,sort_keys=True).encode()).hexdigest(),
                  limitations=["Historical candidates reconstructed with the installed scanner and available eligibility/sector/macro data; not guaranteed point-in-time or survivorship-free.",
                  "Uses the specified local adjusted HLC cache; historical suspensions, corrections and exchange sessions depend on that source. No missing held/fill marks are silently bridged.",
                  "The control is the current production replay, not a previously reported research CAGR. Fractional units, 6% cash yield, next-close fills, estimated costs and no taxes.",
                  "All historical periods are exploratory; 2025–2026 is a continuous-path diagnostic, not a pristine unseen holdout."])
    print("Prepared",len(sessions),"sessions,",len(symbols),"ranked symbols | eligibility",asof,flush=True)
    return records,sessions,manifest,features

def metrics(rows,trades):
    days=pd.to_datetime([r[0] for r in rows]);values=np.array([r[1] for r in rows],float)*CAPITAL/100
    v=np.r_[CAPITAL,values];dd=v/np.maximum.accumulate(v)-1
    years=(days[-1]-days[0]).days/365.2425
    cagr=100*((v[-1]/CAPITAL)**(1/years)-1);mdd=100*dd.min()
    ret=v[1:]/v[:-1]-1;vol=np.std(ret,ddof=1);sharpe=float((np.mean(ret)-.06/252)/vol*np.sqrt(252)) if vol>0 else None
    p=np.array([t["pnl"] for t in trades]);gain=p[p>0];loss=p[p<0];gains=gain.sum()
    k=max(1,math.ceil(len(trades)*.1))
    annual={};prev=CAPITAL
    for year in sorted(set(days.year)):
        last=values[np.flatnonzero(days.year==year)[-1]];annual[str(year)]=100*(last/prev-1);prev=last
    late=np.flatnonzero(days>=pd.Timestamp("2025-01-01"))
    tail=np.r_[values[late[0]-1],values[late]] if len(late) and late[0]>0 else values
    tail_years=(days[-1]-days[max(0,late[0]-1)]).days/365.2425 if len(late) else years
    return dict(cagrPct=cagr,maxDrawdownPct=mdd,calmar=cagr/(-mdd) if mdd<0 else None,sharpe=sharpe,finalCapital=values[-1],
        trades=len(trades),winRatePct=100*float((p>0).mean()) if len(p) else None,profitFactor=float(gains/-loss.sum()) if len(loss) else None,
        avgWinnerPct=float(np.mean([t["netPct"] for t in trades if t["pnl"]>0])) if len(gain) else None,
        topDecileShareOfGrossWinsPct=float(100*sum(sorted(gain,reverse=True)[:k])/gains) if gains else None,
        meanPeakGivebackPctPoints=float(np.mean([max(t["peakGainPct"],t["grossExitGainPct"])-t["grossExitGainPct"] for t in trades])) if trades else None,
        profitProtectionExits=sum(t["exitReason"]=="PROFIT_FLOOR" for t in trades),
        annualReturns=annual,lateCagrPct=float(100*((tail[-1]/tail[0])**(1/tail_years)-1)),
        lateMaxDrawdownPct=float(100*np.min(tail/np.maximum.accumulate(tail)-1)),
        openPositions=rows[-1][2])


# Each variation changes exactly one research family.
RULES={
 "V2_CONTROL":("control",),
 "ATR14":("risk","atr"),
 "VOL20":("risk","vol"),
 "DOWNSIDE20":("risk","down"),
 "BREADTH_40_60":("breadth",40,60),
 "BREADTH_35_55":("breadth",35,55),
 "NIFTY50_REGIME":("index","nifty50"),
 "MIDSMALL400_REGIME":("index","midsmall400"),
 "PRIORITY_ONLY":("rank",0),
 "TIER_BONUS5":("rank",5),
 "TIER_BONUS10":("rank",10),
 "RS55":("rs",.55),
 "RS60":("rs",.60),
 "EMA40_AFTER_075":("ema",((.075,40),)),
 "EMA50_AFTER_075":("ema",((.075,50),)),
 "EMA30_40":("ema",((.075,30),(.20,40))),
 "EMA30_50":("ema",((.075,30),(.40,50))),
 "EMA30_40_50":("ema",((.075,30),(.20,40),(.40,50))),
}

def tier(r):
    return 0 if r["state"]=="ready" else 1 if r["state"]=="emerging" and r.get("earlyPlan") else 2 if r["state"]=="watch" else 3 if r["state"]=="emerging" else 4

def reorder(row,info,rule):
    if rule[0] not in ("rank","rs"):return row
    def key(x):
        r=info[x["symbol"]];t=tier(r);p=r["priority"]
        if rule[0]=="rank":
            # Best tier receives the stated bonus, scaled linearly to zero
            # at independent; not five bonus points per tier.
            return (-(p+rule[1]*(4-t)/4),-p,-r["reason"]["score"],-r["rs"],r["symbol"])
        parts=r["reason"]["parts"];w=rule[1]
        p=np.clip(parts["rs"]/.40*w+(parts["peers"]+parts["respect"]+parts["stability"])/.60*(1-w)+parts["macro"],0,100)
        return (t,-p,-r["reason"]["score"],-r["rs"],r["symbol"])
    return sorted(row,key=key)

def allocation(rule,d,s,base,features,index):
    kind=rule[0]
    if kind=="risk":
        median,vals=features[d]["risk"][rule[1]]
        v=vals.get(s)
        # A missing risk estimate is not silently treated as low volatility.
        factor=np.clip(median/v,.5,1.35) if median and v else .5
        return base*float(factor)
    if kind=="breadth":
        b=features[d]["breadth"]
        return base*(1 if np.isfinite(b) and b>=rule[2] else .75 if np.isfinite(b) and b>=rule[1] else .5)
    if kind=="index":return base*index[rule[1]][d]
    return base

def index_regimes(app,sessions):
    path=app/"market_index_prices.pkl";out={};notes={}
    if not path.is_file():return out,{"missing":"market_index_prices.pkl"}
    fingerprint=sha(path);raw=pd.read_pickle(path)
    for key in ("nifty50","midsmall400"):
        try:
            c=raw[key]["close"].sort_index().astype(float)
            c.index=pd.DatetimeIndex(c.index).tz_localize(None).normalize()
            require(c.index.is_unique,"Duplicate index observations")
            c=c.where(np.isfinite(c)&(c>0))
            require(c.index.min()<=pd.Timestamp(sessions[0])-pd.Timedelta(days=365),"Index lacks warmup")
            e50=c.ewm(span=50,adjust=False,min_periods=50).mean()
            e200=c.ewm(span=200,adjust=False,min_periods=200).mean()
            idx=pd.to_datetime(sessions)
            v=c.reindex(idx);a=e50.reindex(idx);b=e200.reindex(idx)
            require((v.notna()&a.notna()&b.notna()).all(),"Index lacks complete matched dates/EMA warmup")
            # 100% when both averages below index; 50% if below both;
            # 75% otherwise. No forward-filling missing index sessions.
            out[key]=dict(zip(sessions,np.where((v>a)&(v>b),1.,np.where((v<=a)&(v<=b),.5,.75)).tolist()))
            notes[key]="COMPLETE"
        except (KeyError,TypeError,ValueError,RuntimeError,AttributeError) as e:notes[key]=str(e)
    require(sha(path)==fingerprint,"Index input changed during read")
    notes["sha256"]=fingerprint
    return out,notes

def engine(tm,rule,cost,features,index,control=False):
    src=inspect.getsource(tm.replay)
    scope=dict(vars(tm));scope.update(COST=cost,TRADES=[],RULE=rule,FEATURES=features,INDEX=index,allocation=allocation,reorder=reorder)
    if not control:
        patches=[
        ("entry=v,slow=False)","entry=v,slow=False,peak=v,entry_date=d)"),
        ("            if v<(e30 if p['slow'] else e20):exits.append(s)",'''            p['peak']=max(p['peak'],v)
            period=30 if p['slow'] else 20
            if RULE[0]=="ema":
                period=20
                for threshold,n in RULE[1]:
                    if p['peak']>=p['entry']*(1+threshold):period=n
            threshold=e20 if period==20 else e30 if period==30 else FEATURES[d]["ema"][s][period]
            if not good(threshold):return rows,"Missing extended EMA "+d+" "+s
            if v<threshold:
                p['exit_reason']="EMA"+str(period);p['signal_date']=d;exits.append(s)'''),
        ("            if streak>=5:until=i+10;streak=0",'''            TRADES.append(dict(symbol=s,sector=p['sector'],entryDate=p['entry_date'],exitSignal=p['signal_date'],
                exitDate=d,entry=p['entry'],exit=marks[s][0],paid=p['paid'],proceeds=net,pnl=net-p['paid'],
                netPct=100*(net/p['paid']-1),peakGainPct=100*(p['peak']/p['entry']-1),
                grossExitGainPct=100*(marks[s][0]/p['entry']-1),exitReason=p['exit_reason']))
            if streak>=5:until=i+10;streak=0'''),
        ("        for x in r['ranked']:",'        for x in reorder(r["ranked"],FEATURES[d]["rank"],RULE):'),
        ("budget=min(equity*(1/6 if i<until else 1/3),reserved);","budget=min(equity*allocation(RULE,d,s,(1/6 if i<until else 1/3),FEATURES,INDEX),reserved);")]
        for a,b in patches:
            require(src.count(a)==1,"Production replay anchor changed: "+a)
            src=src.replace(a,b,1)
    exec(compile(src,"<isolated V3 replay>","exec"),scope)
    return scope["replay"],scope["TRADES"]

def self_test(tm):
    d=[str(t.date()) for t in pd.bdate_range("2021-01-01",periods=8)]
    prices=[100,100,130,120,115,110,108,105]
    rec={day:{"ranked":[{"symbol":"A","sector":"X"}] if i==0 else [],"marks":{"A":[v,95,125 if i>=3 else 95]}} for i,(day,v) in enumerate(zip(d,prices))}
    feat={day:{"rank":{},"ema":{"A":{40:90,50:90}},"risk":{"atr":(.02,{"A":.04})},"breadth":30} for day in d}
    a,why=tm.replay(rec,d);require(not why,why)
    run,tr=engine(tm,RULES["V2_CONTROL"],.005,feat,{})
    b,why=run(rec,d);require(not why and a==b and len(tr)==1 and tr[0]["exitDate"]==d[4],"Control/next-close parity failed")
    run,tr=engine(tm,RULES["EMA40_AFTER_075"],.005,feat,{})
    b,why=run(rec,d);require(not why and not tr and b[-1][2]==["A"],"EMA40 extension test failed")
    require(allocation(RULES["ATR14"],d[0],"A",1/3,feat,{})==1/6,"ATR sizing failed")
    require(allocation(RULES["BREADTH_40_60"],d[0],"A",1/3,feat,{})==1/6,"Breadth sizing failed")
    print("PASS: synthetic control parity, next-close fills, winner extension, and sizing",flush=True)


WEIGHTS=(40,45,50,55,60,65,70)
PRIMARY=WEIGHTS
COSTS=(.005,.01)
def group_sample(groups,fraction,seed):
    rng=np.random.default_rng(seed);out=set()
    for sec,names in sorted(groups.items()):
        a=sorted(names);n=max(1,round(len(a)*fraction))
        out.update(rng.choice(a,size=min(n,len(a)),replace=False).tolist())
    return out

def split_halves(groups,seed):
    rng=np.random.default_rng(seed);a=set();b=set()
    for sec,names in sorted(groups.items()):
        p=rng.permutation(sorted(names)).tolist()
        # Alternate odd-sized groups to avoid systematically bigger A.
        if len(a)>len(b):p.reverse();a.update(p[1::2]);b.update(p[::2])
        else:a.update(p[::2]);b.update(p[1::2])
    require(not a.intersection(b) and a|b==set().union(*groups.values()),"Split not disjoint/exhaustive")
    return a,b

def restrict(records,allowed):
    return {d:{"marks":r["marks"],"ranked":[x for x in r["ranked"] if x["symbol"] in allowed]} for d,r in records.items()}

def runs(tm,records,features,sessions,weights,costs):
    # Precompute order once per weight, then run exactly the same control
    # replay, with unchanged exit, risk, allocation and cash rules.
    results={};traces={}
    for w in weights:
        rule=("control",) if w==40 else ("rs",w/100)
        rr={d:{"marks":records[d]["marks"],"ranked":reorder(records[d]["ranked"],features[d]["rank"],rule)} for d in sessions}
        for cost in costs:
            run,trades=engine(tm,("control",),cost,features,{})
            rows,why=run(rr,sessions)
            if why or len(rows)!=len(sessions):
                results[(w,cost)]={"valid":False,"reason":why or "Incomplete replay"};continue
            m=metrics(rows,trades)
            # metrics() assumes a 2025 split, so for windows ending before
            # 2025 late metrics are simply redundant; omit in this study.
            for k in ("lateCagrPct","lateMaxDrawdownPct","profitProtectionExits"):m.pop(k,None)
            results[(w,cost)]={"valid":True,**m}
            traces[(w,cost)]=(rows,trades)
    return results,traces

def block_bootstrap(base,alt,seed=9917,n=1000,block=20):
    # Jointly resample consecutive paired daily returns; not a portfolio
    # replay or independent test. Keep the same block indices for both.
    x=np.array([100.]+[r[1] for r in base]);y=np.array([100.]+[r[1] for r in alt])
    a=np.diff(np.log(x));b=np.diff(np.log(y));N=len(a)
    rng=np.random.default_rng(seed);dc=[];dd=[]
    for _ in range(n):
        starts=rng.integers(0,N-block+1,size=math.ceil(N/block))
        ix=(starts[:,None]+np.arange(block)[None,:]).ravel()[:N]
        ca=np.r_[0,np.cumsum(a[ix])];cb=np.r_[0,np.cumsum(b[ix])]
        dc.append(100*(np.exp(cb[-1]*252/N)-np.exp(ca[-1]*252/N)))
        dd.append(100*(np.expm1(np.min(cb-np.maximum.accumulate(cb)))-np.expm1(np.min(ca-np.maximum.accumulate(ca)))))
    dc=np.array(dc);dd=np.array(dd)
    return dict(block=block,n=n,medianDeltaCAGR=float(np.median(dc)),deltaCAGR_p05=float(np.quantile(dc,.05)),
        deltaCAGR_p95=float(np.quantile(dc,.95)),medianDeltaDD=float(np.median(dd)),
        bothImprovePct=float(100*np.mean((dc>0)&(dd>0))),cagrImprovePct=float(100*np.mean(dc>0)),ddImprovePct=float(100*np.mean(dd>0)))


def extra_replay(tm,records,sessions,cost,slots=3,lag=1):
    # Independent implementation for execution and concentration stresses.
    # Parity with production at lag=1/slots=3 is mandatory.
    cash=100.;pos={};pending=[];exits={};streak=0;until=-1;rows=[];last=None;trades=[]
    for i,d in enumerate(sessions):
        r=records[d];marks=r["marks"];required=set(pos)|{x[1] for x in pending if x[0]==i}
        if any(s not in marks or not all(map(tm.good,marks[s])) for s in required):return rows,trades,"Missing held/fill mark: "+d
        if last:cash*=math.exp(math.log1p(tm.CASH)*(pd.Timestamp(d)-pd.Timestamp(last)).days/365.2425)
        last=d
        for s,(due,signal) in list(exits.items()):
            if due!=i:continue
            p=pos.pop(s);net=p["units"]*marks[s][0]*(1-cost/2);cash+=net;del exits[s]
            streak=streak+1 if net<p["paid"] else 0
            if streak>=5:until=i+10;streak=0
            trades.append(dict(symbol=s,sector=p["sector"],entryDate=p["entry_date"],exitSignal=signal,exitDate=d,entry=p["entry"],exit=marks[s][0],paid=p["paid"],proceeds=net,pnl=net-p["paid"],netPct=100*(net/p["paid"]-1),peakGainPct=100*(p["peak"]/p["entry"]-1),grossExitGainPct=100*(marks[s][0]/p["entry"]-1),exitReason="EMA"))
        later=[]
        for due,s,sector,budget in pending:
            if due!=i:later.append((due,s,sector,budget));continue
            require(s not in pos and sector not in {p["sector"] for p in pos.values()} and len(pos)<slots,"Pending allocation collision")
            budget=min(cash,budget);v=marks[s][0]
            if budget>0:pos[s]=dict(sector=sector,paid=budget,units=budget/(v*(1+cost/2)),entry=v,slow=False,peak=v,entry_date=d);cash-=budget
        pending=later
        for s,p in pos.items():
            v,e20,e30=marks[s];p["slow"]=p["slow"] or v>=p["entry"]*(1+tm.TRIGGER)
            p["peak"]=max(p["peak"],v)
            if s not in exits and v<(e30 if p["slow"] else e20):exits[s]=(i+lag,d)
        equity=cash+sum(p["units"]*marks[s][0]*(1-cost/2) for s,p in pos.items())
        rows.append([d,equity,sorted(pos),cash])
        sectors={p["sector"] for p in pos.values()}|{x[2] for x in pending}
        reserved=cash-sum(x[3] for x in pending)
        for x in r["ranked"]:
            if len(pos)+len(pending)>=slots or reserved<=1e-9:break
            s,sector=x["symbol"],x["sector"]
            if s in pos or sector in sectors or s not in marks:continue
            budget=min(equity*(1/(2*slots) if i<until else 1/slots),reserved)
            pending.append((i+lag,s,sector,budget));sectors.add(sector);reserved-=budget
    return rows,trades,""

def factor_order(row,info,donor):
    weights={"rs":.40,"peers":.25,"respect":.20,"stability":.15}
    def key(x):
        r=info[x["symbol"]];p=r["reason"]["parts"]
        score=float(np.clip(r["priority"],0,100))
        # Recompute from raw weighted parts before clipping; transfer ten
        # percentage points from exactly one donor to RS.
        score=float(np.clip(sum(p[k] for k in weights)+p["macro"]+.10*(p["rs"]/.40-p[donor]/weights[donor]),0,100))
        return tier(r),-score,-r["reason"]["score"],-r["rs"],r["symbol"]
    return sorted(row,key=key)

def execution_factor_stress(tm,records,features,sessions,out,trace):
    data=[]
    # Two independent replay mechanics checked against all seven controls.
    ordered={}
    for w in WEIGHTS:
        rule=("control",) if w==40 else ("rs",w/100)
        ordered[w]={d:{"marks":records[d]["marks"],"ranked":reorder(records[d]["ranked"],features[d]["rank"],rule)} for d in sessions}
    for cost in COSTS:
        for w in WEIGHTS:
            rr=ordered[w];rows,trades,why=extra_replay(tm,rr,sessions,cost)
            require(not why and rows==trace[(w,cost)][0],"Execution/concentration control parity failed RS"+str(w))
        for slots,lag in ((2,1),(3,1),(4,1),(5,1),(3,2)):
            pair={}
            for w in WEIGHTS:
                rows,trades,why=extra_replay(tm,ordered[w],sessions,cost,slots,lag)
                pair[w]=dict(valid=False,reason=why) if why else dict(valid=True,**metrics(rows,trades))
            for w,m in pair.items():
                base=pair[40];valid=m["valid"] and base["valid"]
                data.append(dict(family="execution" if lag==2 else "concentration",scenario=f"{slots} stocks / {lag} session lag",weight=w,costPct=cost*100,valid=valid,
                    cagr=m.get("cagrPct"),dd=m.get("maxDrawdownPct"),deltaCagrPP=m["cagrPct"]-base["cagrPct"] if valid else None,
                    deltaDDPP=m["maxDrawdownPct"]-base["maxDrawdownPct"] if valid else None,reason=m.get("reason","")))
        for donor in ("peers","respect","stability"):
            rr={d:{"marks":records[d]["marks"],"ranked":factor_order(records[d]["ranked"],features[d]["rank"],donor)} for d in sessions}
            run,trades=engine(tm,("control",),cost,features,{})
            rows,why=run(rr,sessions);base=metrics(*trace[(40,cost)])
            m=metrics(rows,trades) if not why else {}
            data.append(dict(family="factor_transfer",scenario="10pp "+donor+" to RS",weight=50,costPct=cost*100,valid=not why,
                 cagr=m.get("cagrPct"),dd=m.get("maxDrawdownPct"),deltaCagrPP=m["cagrPct"]-base["cagrPct"] if not why else None,
                 deltaDDPP=m["maxDrawdownPct"]-base["maxDrawdownPct"] if not why else None,reason=why))
    df=pd.DataFrame(data);df.to_csv(out/"execution_factor_concentration.csv",index=False)
    print("\nEXECUTION, CONCENTRATION, AND FACTOR STRESS (matched RS40 within execution/slot scenario)\n"+df.to_string(index=False,float_format=lambda x:f"{x:.2f}"),flush=True)

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"))
    ap.add_argument("--seeds",type=int,default=100);ap.add_argument("--splits",type=int,default=0);ap.add_argument("--rebuild-only",action="store_true")
    args=ap.parse_args();require(1<=args.seeds<=200 and 0<=args.splits<=10,"Invalid seeds or splits");require(not args.rebuild_only or args.splits>0,"Rebuild-only needs splits")
    app=Path(args.app).resolve();os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    from eligible_breadth import read_eligible
    require(tm.COST==.005 and tm.CASH==.06 and tm.TRIGGER==.075,"Production parameters changed")
    self_test(tm)
    cache=app/"prices_hlc.pkl"
    records,sessions,manifest,features=history(app,cache)
    out=Path.home()/"Trinity/research"/("rs-round3-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True,exist_ok=False)
    prior=Path.home()/"Trinity/research/v3-discovery-20261215-195223/report.json"
    if prior.is_file():
        old=json.loads(prior.read_text())
        oldin=old["inputs"]
        require(oldin["inputSHA256"]==manifest["inputSHA256"] and oldin["rankingSHA256"]==manifest["rankingSHA256"],
                "Previous study inputs changed; freeze/recover original inputs before comparison")
    else:old=None
    manifest.update(weights=WEIGHTS,primaryWeights=PRIMARY,costs=COSTS,seedCount=args.seeds,splitCount=args.splits,rebuildOnly=args.rebuild_only,
        runnerSHA256=sha(Path(__file__).resolve()),priorReportFound=bool(old),
        limitations=manifest["limitations"]+[
            "Random candidate exclusion and leave-sector-out preserve original scanner/peer ranks; these are opportunity-availability stresses, not independent market samples.",
            "Disjoint half-universe rebuilds recompute eligible-peer features and scanner selection but keep the same original full mapped RS universe, consistent with production.",
            "All variants and all historical years are retrospective; overlapping rolling windows and random paths are correlated, not independent statistical evidence.",
            "Top-winner removals use realized winners from the full period; these are deliberate post-hoc dependence tests, not tradable rules.",
            "Delay stress uses two-session close execution for both entries and exits; fills remain latched and pending buys reserve cash and sector slots. Concentration scales normal allocation to 1/N and reduced allocation to 1/(2N).",
            "Factor transfer is a full-period diagnostic only, not a validated new strategy.",
            "Paired block bootstrap resamples daily strategy return paths, not stock paths or signal/portfolio decisions. Results are descriptive, not confidence of future performance.",
            "True point-in-time eligibility, delisted stocks and truly unseen future or external-market data are still required to address survivorship and selection bias."])
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2,allow_nan=False))
    comparisons=[];full,trace=runs(tm,records,features,sessions,WEIGHTS,COSTS+(.015,))
    a,_=engine(tm,("control",),.005,features,{},True)
    rows,why=a(records,sessions)
    require(not why and rows==trace[(40,.005)][0],"Full daily control parity failed")
    expected={40:(65.13,-25.78),45:(81.81,-23.48),50:(85.43,-23.48),55:(71.21,-24.04),60:(68.79,-24.04),65:(77.08,-23.46),70:(84.69,-27.48)}
    for w,(c,dd) in expected.items():
        m=full[(w,.005)];require(m["valid"] and abs(m["cagrPct"]-c)<.006 and abs(m["maxDrawdownPct"]-dd)<.006,
            "Prior V3 baseline mismatch for RS"+str(w))
    if old:
        for cost in COSTS:
            for w in (40,55,60):
                name="V2_CONTROL" if w==40 else "RS"+str(w)
                m=next(r for r in old["results"] if r["name"]==name and r["costPct"]==cost*100)
                require(abs(full[(w,cost)]["finalCapital"]-m["finalCapital"])<.01,"Prior exact capital mismatch "+name)
    print("PASS: All seven historical weight results reproduced; control daily parity.",flush=True)

    def add(family,label,res):
        for (w,cost),m in res.items():
            if w==40:continue
            b=res[(40,cost)]
            v=bool(m["valid"] and b["valid"])
            item=dict(family=family,path=label,weight=w,costPct=cost*100,valid=v)
            if v:
                dc=m["cagrPct"]-b["cagrPct"];dd=m["maxDrawdownPct"]-b["maxDrawdownPct"]
                item.update(cagr=m["cagrPct"],dd=m["maxDrawdownPct"],calmar=m["calmar"],trades=m["trades"],
                    controlCagr=b["cagrPct"],controlDD=b["maxDrawdownPct"],deltaCagrPP=dc,deltaDDPP=dd,both=dc>0 and dd>0)
            else:item["reason"]=str(m.get("reason",""))+" | "+str(b.get("reason",""))
            comparisons.append(item)

    add("weights","full",full)
    print("\nFULL PERIOD WEIGHT SENSITIVITY",flush=True)
    for (w,c),m in full.items():
        if m["valid"]:print(f'{100*c:.1f}% RS{w:02d} CAGR {m["cagrPct"]:7.2f}% DD {m["maxDrawdownPct"]:7.2f}% Calmar {m["calmar"] or 0:.2f}',flush=True)

    mapping_df=pd.read_csv("sectors.csv")
    mapping=dict(zip(mapping_df.Symbol.str.strip().str.upper(),mapping_df.Sector.str.strip()))
    boot=[]
    if not args.rebuild_only:
        def period(label,lo,hi,family):
            ds=[d for d in sessions if lo<=d<=hi]
            if len(ds)<60:return
            z,_=runs(tm,records,features,ds,PRIMARY,COSTS)
            add(family,label,z)
            print("PERIOD",label,ds[0],ds[-1],flush=True)

        for y in range(2021,2027):period(str(y),f"{y}-01-01",f"{y}-12-31","calendar_year")
        for label,lo,hi in (("2020-22",START,"2022-12-31"),("2023-24","2023-01-01","2024-12-31"),("2025-26","2025-01-01",END)):
            period(label,lo,hi,"nonoverlap")
        for years in (1,2,3):
            for t in pd.date_range("2021-01-01","2026-01-01",freq="6MS"):
                hi=t+pd.DateOffset(years=years)-pd.Timedelta(days=1)
                if hi>pd.Timestamp(END):continue
                period(str(t.date()),str(t.date()),str(hi.date()),"rolling_"+str(years)+"y")

        candidate=set(x["symbol"] for d in sessions for x in records[d]["ranked"])
        groups={}
        for s in sorted(candidate):groups.setdefault(mapping[s],set()).add(s)
        print("\nCandidate availability stresses:",len(candidate),"stocks,",len(groups),"sectors",flush=True)
        for sec,names in sorted(groups.items()):
            z,_=runs(tm,restrict(records,candidate-names),features,sessions,PRIMARY,COSTS)
            add("leave_sector_out",sec,z)
        # Remove strongest realized profit contributors separately for RS40,
        # RS55 and RS60. Union ensures no strategy keeps its own top names.
        tops={}
        for w in PRIMARY:
            by={}
            for t in trace[(w,.005)][1]:
                by[t["symbol"]]=by.get(t["symbol"],0)+t["pnl"]
            tops[w]=[s for s,p in sorted(by.items(),key=lambda x:(-x[1],x[0])) if p>0]
        for n in (1,3,5,10):
            excluded=set().union(*(set(tops[w][:n]) for w in PRIMARY))
            z,_=runs(tm,restrict(records,candidate-excluded),features,sessions,PRIMARY,COSTS)
            add("remove_top_winners","union_top"+str(n),z)
            print("Removed union of top",n,"profit contributors:",len(excluded),"stocks",flush=True)
        (out/"excluded_winners.json").write_text(json.dumps(tops,indent=2))
        for frac in (.70,.85,.95):
            for seed in range(args.seeds):
                allowed=group_sample(groups,frac,seed+73109)
                z,_=runs(tm,restrict(records,allowed),features,sessions,PRIMARY,COSTS)
                add("random_"+str(int(frac*100)),str(seed),z)
                if (seed+1)%10==0:print(f"Random {frac:.0%} universe {seed+1}/{args.seeds}",flush=True)
            pd.DataFrame(comparisons).to_csv(out/"comparison.partial.csv",index=False)

        boot=[]
        for w in WEIGHTS[1:]:
            for cost in COSTS:
                for block in (20,60):
                    boot.append(dict(weight=w,costPct=cost*100,**block_bootstrap(trace[(40,cost)][0],trace[(w,cost)][0],block=block)))
        pd.DataFrame(boot).to_csv(out/"paired_block_bootstrap.csv",index=False)

        execution_factor_stress(tm,records,features,sessions,out,trace)
    # Actual alternative eligible universes. Rebuild historical scanner
    # with each disjoint subset rather than filtering its existing output.
    # Free the full mark maps before doing the expensive rebuilds.
    del records,features,trace,full
    import gc;gc.collect()
    rebuilds=[]
    if args.splits:
        eligible,_=read_eligible()
        eg={}
        for s in sorted(set(eligible).intersection(mapping)):eg.setdefault(mapping[s],set()).add(s)
        subsets=[(f"{seed+1}-{half+1}",subset) for seed in range(args.splits) for half,subset in enumerate(split_halves(eg,48122+seed))]
        for j,subset in subsets:
            print(f"\nREBUILD HALF {j}: {len(subset)} eligible symbols",flush=True)
            r,ds,meta,f=history(app,cache,subset)
            require(meta["inputSHA256"]==manifest["inputSHA256"] and meta["sourceSHA256"]==manifest["sourceSHA256"],"Inputs changed during alternate rebuild")
            require(ds==sessions,"Alternate universe changed session calendar")
            z,_=runs(tm,r,f,ds,PRIMARY,COSTS);add("rebuilt_half",str(j),z)
            rebuilds.append(dict(half=j,eligible=len(subset),symbols=sorted(subset),rankingSHA256=meta["rankingSHA256"]))
            del r,ds,meta,f,z;gc.collect()
            pd.DataFrame(comparisons).to_csv(out/"comparison.partial.csv",index=False)
    (out/"rebuilds.json").write_text(json.dumps(rebuilds,indent=2))
    df=pd.DataFrame(comparisons);df.to_csv(out/"comparison.csv",index=False)
    summary=[]
    for (family,w,cost),g in df.groupby(["family","weight","costPct"]):
        a=g[g.valid]
        row=dict(family=family,weight=int(w),costPct=float(cost),valid=int(len(a)),total=int(len(g)))
        if len(a):
            row.update(medianDeltaCAGR=a.deltaCagrPP.median(),medianDeltaDD=a.deltaDDPP.median(),
                cagrImprovePct=100*(a.deltaCagrPP>0).mean(),ddImprovePct=100*(a.deltaDDPP>0).mean(),
                bothImprovePct=100*a.both.astype(bool).mean(),worstDeltaCAGR=a.deltaCagrPP.min(),worstDeltaDD=a.deltaDDPP.min())
        summary.append(row)
    table=pd.DataFrame(summary);table.to_csv(out/"summary.csv",index=False)
    print("\nROBUSTNESS SUMMARY (positive delta = improvement)\n"+table.to_string(index=False,float_format=lambda x:f"{x:.2f}"),flush=True)
    print("\nPERIOD DETAIL\n"+df[df.family.isin(["calendar_year","nonoverlap","rolling_1y","rolling_2y","rolling_3y","rebuilt_half","remove_top_winners"])][["family","path","weight","costPct","valid","deltaCagrPP","deltaDDPP","both"]].to_string(index=False,float_format=lambda x:f"{x:.2f}"),flush=True)
    print("\nPAIRED BLOCK BOOTSTRAP (descriptive only)\n"+pd.DataFrame(boot).to_string(index=False,float_format=lambda x:f"{x:.2f}"),flush=True)
    (out/"report.json").write_text(json.dumps(dict(inputs=manifest,summary=summary,bootstrap=boot,rebuilds=rebuilds),indent=2,allow_nan=False,default=lambda x:x.item() if isinstance(x,np.generic) else str(x)))
    print("Research output:",out,flush=True)
    print("No production changes. Not a genuinely unseen holdout.",flush=True)
if __name__=="__main__":main()
