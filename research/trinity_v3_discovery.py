"""Isolated Trinity V3 research: no live writes, orders, or service changes."""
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

def history(app,cache_path):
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
    # All features use only completed bars through the signal day.
    ret=c.pct_change(fill_method=None)
    breadth=(100*((c[sorted(eligible.intersection(c.columns))]>c[sorted(eligible.intersection(c.columns))].ewm(span=20,adjust=False,min_periods=20).mean())&c[sorted(eligible.intersection(c.columns))].notna()).sum(axis=1)/c[sorted(eligible.intersection(c.columns))].notna().sum(axis=1).replace(0,np.nan)).loc[days]
    # ATR uses true range including yesterday's close, normalized by price.
    prev=c.shift()
    tr=pd.DataFrame(np.maximum(np.maximum((h-l).to_numpy(),(h-prev).abs().to_numpy()),(l-prev).abs().to_numpy()),index=c.index,columns=c.columns)
    risk={"atr":(tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean()/c).loc[days],
          "vol":ret.rolling(20,min_periods=20).std().loc[days],
          "down":np.sqrt(ret.clip(upper=0).pow(2).rolling(20,min_periods=20).mean()).loc[days]}
    del radar,cache,sliced,h,l,raw,ret,tr,prev
    require(bool(symbols),"No historical candidates")
    names=sorted(symbols);c=c[names]
    e20=c.ewm(span=20,adjust=False,min_periods=20).mean().loc[days]
    e30=c.ewm(span=30,adjust=False,min_periods=30).mean().loc[days]
    arr=c.loc[days].to_numpy(float);a20=e20.to_numpy(float);a30=e30.to_numpy(float)
    valid=np.isfinite(arr)&np.isfinite(a20)&np.isfinite(a30)&(arr>0)&(a20>0)&(a30>0)
    extra={p:c.ewm(span=p,adjust=False,min_periods=p).mean().loc[days].to_numpy(float) for p in (40,50)}
    records={};features={}
    for i,d in enumerate(sessions):
        marks={names[j]:[float(arr[i,j]),float(a20[i,j]),float(a30[i,j])] for j in np.flatnonzero(valid[i])}
        records[d]={"marks":marks,"ranked":[r for r in choices[d] if r["symbol"] in marks]}
        features[d]={"rank":details[d],"ema":{names[j]:{p:float(a[i,j]) for p,a in extra.items()} for j in np.flatnonzero(valid[i])},
                     "risk":{},"breadth":float(breadth.iloc[i])}
        for kind,frame in risk.items():
            values=frame.iloc[i]
            eligible_values=[float(values[s]) for s in details[d] if s in marks and tm.good(values[s])]
            median=float(np.median(eligible_values)) if eligible_values else None
            features[d]["risk"][kind]=(median,{s:float(values[s]) for s in details[d] if s in marks and tm.good(values[s])})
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

def main():
    p=argparse.ArgumentParser();p.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"));p.add_argument("--self-test",action="store_true");args=p.parse_args()
    app=Path(args.app).resolve();os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    require(tm.COST==.005 and tm.CASH==.06 and tm.TRIGGER==.075,"Production parameters changed")
    self_test(tm)
    if args.self_test:return
    records,sessions,manifest,features=history(app,app/"prices_hlc.pkl")
    index,notes=index_regimes(app,sessions)
    out=Path.home()/"Trinity/research"/("v3-discovery-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True,exist_ok=False)
    manifest.update(rules=RULES,indexCoverage=notes,runnerSHA256=sha(Path(__file__).resolve()),capital=CAPITAL,costs=[.005,.01],
        riskSizing="Entry only: median ranked-candidate risk / candidate risk clipped to 0.5–1.35 times ordinary allocation; same loss-streak factor and cash cap. Missing risk uses 0.5.",
        breadthSizing="Eligible stocks above EMA20 among available closes, no exit rule changes.",
        limitations=manifest["limitations"]+["Candidate data for 2025–2026 was previously inspected; no genuine holdout. No automatic strategy promotion.","Risk sizing can leave cash or concentrate capital in low-volatility stocks. No daily rebalancing."])
    prior=Path.home()/"Trinity/research/profit-protection-20261215-192814/report.json"
    if prior.is_file():
        prev=json.loads(prior.read_text());prev_in=prev["inputs"]
        manifest["priorRankingMatch"]=prev_in.get("rankingSHA256")==manifest["rankingSHA256"]
        manifest["priorInputMatch"]=prev_in.get("inputSHA256")==manifest["inputSHA256"]
        print("Prior research ranking/input matches:",manifest["priorRankingMatch"],manifest["priorInputMatch"],flush=True)
    else:prev=None;print("Prior detailed report not found; comparing reported baseline only.",flush=True)
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2,allow_nan=False))
    results=[]
    for cost in (.005,.01):
        base,_=engine(tm,RULES["V2_CONTROL"],cost,features,index,True)
        control,why=base(records,sessions);require(not why and len(control)==len(sessions),"Control invalid: "+why)
        run,trades=engine(tm,RULES["V2_CONTROL"],cost,features,index)
        rows,why=run(records,sessions);require(not why and rows==control,"Historical daily control parity failed")
        baseline=metrics(rows,trades)
        expected=(65.13,-25.78) if cost==.005 else (56.93,-33.36)
        match=abs(baseline["cagrPct"]-expected[0])<.006 and abs(baseline["maxDrawdownPct"]-expected[1])<.006
        if prev:
            old=next(r for r in prev["results"] if r["name"]=="V2_CONTROL" and r["costPct"]==cost*100)
            if manifest["priorRankingMatch"] and manifest["priorInputMatch"]:
                require(abs(baseline["finalCapital"]-old["finalCapital"])<.01,"Same-input prior control mismatch")
        print(f"CONTROL {cost*100:.1f}%: {baseline['cagrPct']:.2f}% CAGR, {baseline['maxDrawdownPct']:.2f}% DD | prior rounded match: {match}",flush=True)
        for name,rule in RULES.items():
            if rule[0]=="index" and rule[1] not in index:
                results.append(dict(name=name,family=rule[0],costPct=cost*100,valid=False,reason=notes.get(rule[1],"Index unavailable")));continue
            run,trades=engine(tm,rule,cost,features,index)
            rows,why=run(records,sessions)
            if why or len(rows)!=len(sessions):
                results.append(dict(name=name,family=rule[0],costPct=cost*100,valid=False,reason=why or "Incomplete replay"));continue
            m=metrics(rows,trades);m.pop("profitProtectionExits",None)
            dc=m["cagrPct"]-baseline["cagrPct"];dd=m["maxDrawdownPct"]-baseline["maxDrawdownPct"]
            results.append(dict(name=name,family=rule[0],costPct=cost*100,valid=True,priorControlMatch=match,deltaCagrPP=dc,deltaDrawdownPP=dd,**m))
            tag=name+"_"+str(round(cost*10000))+"bp"
            pd.DataFrame([dict(date=d,equity=v*CAPITAL/100,holdings=";".join(h),cash=c*CAPITAL/100) for d,v,h,c in rows]).to_csv(out/(tag+"_equity.csv"),index=False)
            pd.DataFrame([{**t,"paid":t["paid"]*CAPITAL/100,"proceeds":t["proceeds"]*CAPITAL/100,"pnl":t["pnl"]*CAPITAL/100} for t in trades]).to_csv(out/(tag+"_trades.csv"),index=False)
            print(f'{cost*100:.1f}% {name:22s} CAGR {m["cagrPct"]:7.2f}% DD {m["maxDrawdownPct"]:7.2f}% Calmar {m["calmar"] or 0:5.2f} Trades {m["trades"]:4d}',flush=True)
    passes=[]
    for name in RULES:
        if name=="V2_CONTROL":continue
        r=[x for x in results if x["name"]==name and x["valid"]]
        if len(r)==2 and all(x["deltaCagrPP"]>0 and x["deltaDrawdownPP"]>0 for x in r):passes.append(name)
    df=pd.DataFrame(results);df.to_csv(out/"comparison.csv",index=False)
    cols=["name","costPct","valid","cagrPct","maxDrawdownPct","calmar","sharpe","finalCapital","trades","winRatePct","deltaCagrPP","deltaDrawdownPP","lateCagrPct","lateMaxDrawdownPct"]
    print("\nFULL COMPARISON\n"+df[cols].to_string(index=False,float_format=lambda x:f"{x:.2f}"),flush=True)
    print("Improved BOTH CAGR and drawdown at BOTH costs:",passes or "NONE",flush=True)
    for x in results:
        if not x["valid"]:print("SKIPPED/INVALID:",x["name"],x["costPct"],x["reason"],flush=True)
    (out/"report.json").write_text(json.dumps(dict(inputs=manifest,results=results,bothCostDominators=passes),indent=2,allow_nan=False,default=lambda x:x.item() if isinstance(x,np.generic) else str(x)))
    print("Research output:",out,flush=True)
    print("No production changes; retrospective screening only.",flush=True)
if __name__=="__main__":main()
