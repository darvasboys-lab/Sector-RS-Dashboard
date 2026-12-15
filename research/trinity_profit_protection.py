"""Read-only historical Trinity V2.0 profit protection research.

Run from the active app with its Python. All output goes outside production.
Reconstructs historical ranking using the actual installed scanner and V2 ranking.
Retrospective universe/macro inputs: not a point-in-time historical proof.
"""
import argparse, hashlib, inspect, json, math, os, sys, time
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd

START="2020-12-07"
END="2026-12-11"
CAPITAL=3_000_000.
RULES={
    "V2_CONTROL":("control",),
    "LOCK15_50":("lock",.15,.50),
    "LOCK20_50":("lock",.20,.50),
    "LOCK25_50":("lock",.25,.50),
    "LOCK30_50":("lock",.30,.50),
    "LOCK25_70":("lock",.25,.70),
    "LOCK40_70":("lock",.40,.70),
    "TARGET15":("target",.15),
    "TARGET25":("target",.25),
    "TARGET40":("target",.40),
    "LOCK15_FLOOR5":("floor",.15,.05),
    "TRAIL25_10":("trail",.25,.10),
    "EMA20_AFTER30":("ema20",.30),
}

def require(test,msg):
    if not test:raise RuntimeError(msg)
def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def protected_exit(rule,entry,peak,close,e20,e30,slow):
    kind=rule[0]; gain=peak/entry-1
    ema=e30 if slow else e20
    # Peak is the highest observed completed-session close since actual fill.
    # No intraday highs, no same-day fills, no reset after a pullback.
    armed=len(rule)>1 and gain+1e-12>=rule[1]
    floor=None
    if kind=="ema20" and armed:ema=e20
    if kind=="lock" and armed:floor=entry+(peak-entry)*rule[2]
    elif kind=="floor" and armed:floor=entry*(1+rule[2])
    elif kind=="trail" and armed:floor=peak*(1-rule[2])
    if kind=="target" and close>=entry*(1+rule[1]):return "TARGET"
    if floor is not None and close<floor:return "PROFIT_FLOOR"
    if close<ema:return "EMA20" if (not slow or kind=="ema20" and armed) else "EMA30"
    return None

def make_engine(tm,rule,cost,modified):
    # Clone the live function, not the whole module; assert each exact anchor.
    # Its allocations, cash interest, loss streak, reserve and exit order
    # remain byte-for-byte identical. Cost is local to this research scope.
    source=inspect.getsource(tm.replay)
    scope=dict(vars(tm));scope.update(COST=cost,TRADES=[],RULE=rule,protected_exit=protected_exit)
    if modified:
        patches=[
          ("entry=v,slow=False)","entry=v,slow=False,peak=v,entry_date=d)"),
          ("            if v<(e30 if p['slow'] else e20):exits.append(s)",
           """            p['peak']=max(p['peak'],v)
            reason=protected_exit(RULE,p['entry'],p['peak'],v,e20,e30,p['slow'])
            if reason:
                p['exit_reason']=reason;p['signal_date']=d;exits.append(s)"""),
          ("            if streak>=5:until=i+10;streak=0",
           """            TRADES.append(dict(symbol=s,sector=p['sector'],entryDate=p['entry_date'],
                exitSignal=p['signal_date'],exitDate=d,entry=p['entry'],exit=marks[s][0],
                paid=p['paid'],proceeds=net,pnl=net-p['paid'],netPct=100*(net/p['paid']-1),
                peakGainPct=100*(p['peak']/p['entry']-1),grossExitGainPct=100*(marks[s][0]/p['entry']-1),
                exitReason=p['exit_reason']))
            if streak>=5:until=i+10;streak=0""")]
        for a,b in patches:
            require(source.count(a)==1,"Production replay anchor changed; no results: "+a)
            source=source.replace(a,b,1)
    exec(compile(source,"<research-only replay>","exec"),scope)
    return scope["replay"],scope["TRADES"]

def test(tm):
    # Verify the unmodified production replay agrees on every daily
    # equity, holdings and cash value with the instrumented control.
    dates=[d.strftime("%Y-%m-%d") for d in pd.bdate_range("2021-01-01",periods=8)]
    prices=[100,100,130,140,119,114,112,110]
    records={d:{"ranked":[{"symbol":"X","sector":"X"}] if i==0 else [],"marks":{"X":[v,90,90]}} for i,(d,v) in enumerate(zip(dates,prices))}
    base,why=tm.replay(records,dates); require(not why,why)
    replay,trades=make_engine(tm,RULES["V2_CONTROL"],.005,True)
    rows,why=replay(records,dates);require(not why and rows==base and not trades,"Synthetic baseline mismatch")
    replay,trades=make_engine(tm,RULES["LOCK25_50"],.005,True)
    rows,why=replay(records,dates)
    require(not why and len(trades)==1 and trades[0]["exitSignal"]==dates[4] and trades[0]["exitDate"]==dates[5] and trades[0]["exit"]==114,"Next-close profit floor test failed")
    require(protected_exit(("lock",.25,.5),100,140,120,90,90,True) is None,"Floor equality incorrectly triggers")
    require(protected_exit(("lock",.25,.5),100,124,110,90,90,True) is None,"Floor armed too early")
    require(protected_exit(("lock",.25,.5),100,140,119,90,90,True)=="PROFIT_FLOOR","Peak floor incorrect")
    require(protected_exit(("control",),100,140,95,105,94,True) is None,"EMA30 extension lost")
    require(protected_exit(("ema20",.30),100,140,95,105,94,True)=="EMA20","EMA20 return failed")
    print("PASS: exact control parity, permanent peak floor, activation, EMA extension and next-close exit",flush=True)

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
    choices={};symbols=set()
    for d in sessions:
        require(d in radar["dates"],"Missing historical scanner session "+d)
        ms=macro_snapshot(d,macro)
        rows=dashboard_rank(radar["dates"][d]["rows"],ms,eligible)
        ranked=tm.ranked([explain_ranked(r,ms,i) for i,r in enumerate(rows,1)])
        choices[d]=[{"symbol":r["symbol"],"sector":r["sector"]} for r in ranked]
        symbols.update(r["symbol"] for r in ranked)
    del radar,cache,sliced,h,l,raw
    require(bool(symbols),"No historical candidates")
    names=sorted(symbols);c=c[names]
    e20=c.ewm(span=20,adjust=False,min_periods=20).mean().loc[days]
    e30=c.ewm(span=30,adjust=False,min_periods=30).mean().loc[days]
    arr=c.loc[days].to_numpy(float);a20=e20.to_numpy(float);a30=e30.to_numpy(float)
    valid=np.isfinite(arr)&np.isfinite(a20)&np.isfinite(a30)&(arr>0)&(a20>0)&(a30>0)
    records={}
    for i,d in enumerate(sessions):
        marks={names[j]:[float(arr[i,j]),float(a20[i,j]),float(a30[i,j])] for j in np.flatnonzero(valid[i])}
        records[d]={"marks":marks,"ranked":[r for r in choices[d] if r["symbol"] in marks]}
    require(all(sha(p)==fingerprints[str(p)] for p in paths),"Input changed during read; retry with a frozen snapshot")
    require(all(sha(app/n)==h for n,h in code.items()),"Active research source changed during read")
    manifest=dict(period=[START,END],sessions=len(sessions),candidateSymbols=len(symbols),eligibleCount=len(eligible),eligibilityAsOf=asof,inputSHA256=fingerprints,sourceSHA256=code,
                  rankingSHA256=hashlib.sha256(json.dumps(choices,sort_keys=True).encode()).hexdigest(),
                  limitations=["Historical candidates reconstructed with the installed scanner and available eligibility/sector/macro data; not guaranteed point-in-time or survivorship-free.",
                  "Uses the specified local adjusted HLC cache; historical suspensions, corrections and exchange sessions depend on that source. No missing held/fill marks are silently bridged.",
                  "The control is the current production replay, not a previously reported research CAGR. Fractional units, 6% cash yield, next-close fills, estimated costs and no taxes.",
                  "All historical periods are exploratory; 2025–2026 is a continuous-path diagnostic, not a pristine unseen holdout."])
    print("Prepared",len(sessions),"sessions,",len(symbols),"ranked symbols | eligibility",asof,flush=True)
    return records,sessions,manifest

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

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"));ap.add_argument("--cache");ap.add_argument("--self-test",action="store_true");args=ap.parse_args()
    app=Path(args.app).resolve();require(app.is_dir(),"Active app unavailable")
    os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    require(tm.COST==.005 and tm.CASH==.06 and tm.TRIGGER==.075,"Current V2 cost/cash/EMA activation differs")
    test(tm)
    if args.self_test:return
    cache=Path(args.cache).expanduser().resolve() if args.cache else app/"prices_hlc.pkl"
    require(cache.is_file(),"Historical price cache not found")
    records,sessions,manifest=history(app,cache)
    out=Path.home()/"Trinity/research"/("profit-protection-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True,exist_ok=False)
    manifest.update(capital=CAPITAL,rules=RULES,costs=[.005,.01],runnerSHA256=sha(Path(__file__).resolve()))
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2,allow_nan=False))
    results=[]
    for cost in (.005,.01):
        original,_=make_engine(tm,RULES["V2_CONTROL"],cost,False)
        control,issue=original(records,sessions)
        require(not issue and len(control)==len(sessions),"CONTROL INVALID: "+str(issue))
        for name,rule in RULES.items():
            run,trades=make_engine(tm,rule,cost,True)
            rows,why=run(records,sessions)
            if why or len(rows)!=len(sessions):
                results.append(dict(name=name,costPct=cost*100,valid=False,reason=why or "Incomplete replay"))
                print("INVALID",name,why,flush=True);continue
            if name=="V2_CONTROL":require(rows==control,"Full historical control parity failed")
            m=metrics(rows,trades);result=dict(name=name,costPct=cost*100,valid=True,**m);results.append(result)
            tag=name+"_"+str(int(cost*10000))+"bp"
            pd.DataFrame([dict(date=d,equity=v*CAPITAL/100,holdings=";".join(h),cash=c*CAPITAL/100) for d,v,h,c in rows]).to_csv(out/(tag+"_equity.csv"),index=False)
            pd.DataFrame([{**t,"paid":t["paid"]*CAPITAL/100,"proceeds":t["proceeds"]*CAPITAL/100,"pnl":t["pnl"]*CAPITAL/100} for t in trades]).to_csv(out/(tag+"_trades.csv"),index=False)
            print(f'{cost*100:.1f}% {name:18s} CAGR {m["cagrPct"]:7.2f}% DD {m["maxDrawdownPct"]:7.2f}% Calmar {m["calmar"] or 0:5.2f} Trades {m["trades"]:4d} Profit exits {m["profitProtectionExits"]:3d}',flush=True)
    for r in results:
        if not r["valid"]:continue
        b=next(x for x in results if x["name"]=="V2_CONTROL" and x["costPct"]==r["costPct"])
        r["deltaCagrPP"]=r["cagrPct"]-b["cagrPct"];r["deltaDrawdownPP"]=r["maxDrawdownPct"]-b["maxDrawdownPct"]
    (out/"report.json").write_text(json.dumps(dict(inputs=manifest,results=results),indent=2,allow_nan=False,default=lambda x:x.item() if isinstance(x,np.generic) else str(x)))
    df=pd.DataFrame(results);df.to_csv(out/"comparison.csv",index=False)
    cols=["name","costPct","valid","cagrPct","maxDrawdownPct","calmar","sharpe","finalCapital","trades","winRatePct","deltaCagrPP","deltaDrawdownPP","lateCagrPct","lateMaxDrawdownPct"]
    print("\nCOMPARISON (positive DD delta = smaller drawdown)\n"+df[cols].to_string(index=False,float_format=lambda x:f"{x:.2f}"),flush=True)
    print("Research output:",out,flush=True)
    print("Production portfolios, feeds, and services unchanged.",flush=True)
if __name__=="__main__":main()
