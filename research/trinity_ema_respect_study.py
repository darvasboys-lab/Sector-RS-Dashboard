"""Research-only EMA respect weight sensitivity; no live changes."""
import argparse, inspect, json, math, os, sys
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import trinity_drawdown_frontier as f

BASE=np.array([.40,.25,.20,.15])
KEYS=("rs","peers","respect","stability")
COSTS=(.005,.01,.015)
def configs():
    out={"RS40":BASE.copy(),"RS50":np.array([.50,.25*5/6,.20*5/6,.15*5/6])}
    for e in (30,40,50,60,70,80,100):
        w=BASE*(1-e/100)/.80;w[2]=e/100;out["EMA"+str(e)]=w
    for rs,levels in ((40,(30,40,50,60)),(50,(20,25,30,40,50))):
        for e in levels:
            rem=1-(rs+e)/100
            out[f"RS{rs}_EMA{e}"]=np.array([rs/100,rem*.625,e/100,rem*.375])
    for w in out.values():f.require(abs(sum(w)-1)<1e-12 and min(w)>=-1e-12,"Bad weights")
    return out

def ranked_for(name,w,records,sessions,features):
    result={}
    for d in sessions:
        row=records[d];info=features[d]["rank"]
        if name=="RS40":ranked=row["ranked"]
        elif name=="RS50":ranked=f.reorder(row["ranked"],info,("rs",.5))
        else:
            def key(x):
                r=info[x["symbol"]];p=r["reason"]["parts"]
                raw=np.array([p[k] for k in KEYS])/BASE
                score=float(np.clip(np.dot(raw,w)+p["macro"],0,100))
                return (f.tier(r),-score,-r["reason"]["score"],-r["rs"],r["symbol"])
            ranked=sorted(row["ranked"],key=key)
        result[d]={"marks":row["marks"],"ranked":ranked}
    return result

def instrument(tm,cost):
    src=inspect.getsource(tm.replay);trades=[]
    patches=[
      ("entry=v,slow=False)","entry=v,slow=False,entry_date=d,peak=v)"),
      ("            if v<(e30 if p['slow'] else e20):exits.append(s)", """            p["peak"]=max(p["peak"],v)
            if v<(e30 if p['slow'] else e20):
                p["exit_signal"]=d
                p["exit_reason"]="EMA30" if p["slow"] else "EMA20"
                exits.append(s)"""),
      ("            if streak>=5:until=i+10;streak=0", """            TRADES.append(dict(symbol=s,sector=p["sector"],entryDate=p["entry_date"],exitSignal=p["exit_signal"],exitDate=d,entryPrice=p["entry"],exitPrice=marks[s][0],netPct=100*(net/p["paid"]-1),pnl=net-p["paid"],peakPct=100*(p["peak"]/p["entry"]-1),exitReason=p["exit_reason"],status="CLOSED"))
            if streak>=5:until=i+10;streak=0"""),
      ("    return rows,''", """    for s,p in pos.items():
        v=records[sessions[-1]]["marks"][s][0]
        net=p["units"]*v*(1-COST/2)
        TRADES.append(dict(symbol=s,sector=p["sector"],entryDate=p["entry_date"],markDate=sessions[-1],entryPrice=p["entry"],markPrice=v,netPct=100*(net/p["paid"]-1),pnl=net-p["paid"],peakPct=100*(p["peak"]/p["entry"]-1),status="OPEN"))
    return rows,''""")]
    for a,b in patches:
        f.require(src.count(a)==1,"Replay anchor changed: "+a)
        src=src.replace(a,b,1)
    scope=dict(vars(tm));scope.update(COST=cost,CASH=.06,TRADES=trades)
    exec(compile(src,"<EMA respect trade audit>","exec"),scope)
    return scope["replay"],trades

def metrics(rows):
    e=np.array([100.]+[r[1] for r in rows],float)
    f.require(np.isfinite(e).all() and (e>0).all(),"Invalid equity")
    years=(pd.Timestamp(rows[-1][0])-pd.Timestamp(rows[0][0])).days/365.2425
    cagr=100*((e[-1]/100)**(1/years)-1)
    dd=100*np.min(e/np.maximum.accumulate(e)-1)
    return dict(cagr=cagr,dd=dd,calmar=cagr/-dd if dd<0 else None,finalCapital=e[-1]*f.CAPITAL/100)

def checked(run,record,days):
    rows,why=run(record,days);f.require(not why and len(rows)==len(days),"Replay failed: "+why)
    return rows

def annual(rows):
    e=pd.Series([r[1] for r in rows],index=pd.to_datetime([r[0] for r in rows]))
    y=e.groupby(e.index.year).last()
    return 100*(y/y.shift().fillna(100)-1)

def trade_stats(tr):
    t=pd.DataFrame(tr);q=t[t.status=="CLOSED"];win=q.netPct>0;loss=q.netPct<0
    days=(pd.to_datetime(q.exitDate)-pd.to_datetime(q.entryDate)).dt.days
    pnl=q.pnl
    return dict(closed=len(q),open=int((t.status=="OPEN").sum()),winRate=100*win.mean(),meanWinner=q.loc[win,"netPct"].mean(),meanLoser=q.loc[loss,"netPct"].mean(),medianTrade=q.netPct.median(),meanHoldingDays=days.mean(),
       ema20Exits=int((q.exitReason=="EMA20").sum()),ema30Exits=int((q.exitReason=="EMA30").sum()),
       winners25=int((q.netPct>=25).sum()),winners50=int((q.netPct>=50).sum()),winners100=int((q.netPct>=100).sum()),
       profitFactor=pnl[pnl>0].sum()/-pnl[pnl<0].sum() if (pnl<0).any() else None)

def main():
    p=argparse.ArgumentParser();p.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"));p.add_argument("--prior",default=str(Path.home()/"Trinity/research/drawdown-frontier-20261215-233724"));p.add_argument("--samples",type=int,default=30)
    args=p.parse_args();f.require(args.samples>0,"samples must be positive")
    app=Path(args.app).resolve();prior=Path(args.prior).resolve();os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    records,sessions,manifest,features=f.history(app,app/"prices_hlc.pkl")
    old=json.loads((prior/"inputs.json").read_text())
    for key in ("inputSHA256","sourceSHA256","rankingSHA256"):f.require(old[key]==manifest[key],"Prior fingerprint changed: "+key)
    saved=pd.read_csv(prior/"full_equity.csv",usecols=["name","costPct","cashYieldPct","date","equity"],dtype={"date":str})
    weights=configs();ordered={n:ranked_for(n,w,records,sessions,features) for n,w in weights.items()}
    native={c:f.make_replay(tm,c,.06,1.,"FIXED",features,modified=False) for c in COSTS}
    for n in ("RS40","RS50"):
        rows=checked(native[.005],ordered[n],sessions);e=saved[(saved.name==n+"_100_FIXED")&(saved.costPct==.5)&(saved.cashYieldPct==6)].sort_values("date")
        f.require(e.date.tolist()==[r[0] for r in rows] and np.allclose(e.equity,np.array([r[1] for r in rows])*f.CAPITAL/100,rtol=1e-10,atol=1e-7),"Previous daily equity mismatch "+n)
    print("PASS: RS40/RS50 exact saved daily equity parity",flush=True)
    out=Path.home()/"Trinity/research"/("ema-respect-"+datetime.now().strftime("%Y%m%d-%H%M%S"));out.mkdir(parents=True,exist_ok=False)
    full=[];yearly=[];trade_rows=[];curves=[]
    for cost in COSTS:
        for n,w in weights.items():
            run,tr=instrument(tm,cost);rows=checked(run,ordered[n],sessions)
            f.require(rows==checked(native[cost],ordered[n],sessions),"Instrumented replay parity failed "+n)
            m=metrics(rows);full.append(dict(name=n,costPct=100*cost,rs=100*w[0],peers=100*w[1],respect=100*w[2],stability=100*w[3],**m,**trade_stats(tr)))
            yearly.append(dict(name=n,costPct=100*cost,**{str(y):v for y,v in annual(rows).items()}))
            trade_rows.extend(dict(name=n,costPct=100*cost,**t) for t in tr)
            curves.extend(dict(name=n,costPct=100*cost,date=d,equity=v*f.CAPITAL/100,cash=c*f.CAPITAL/100) for d,v,_,c in rows)
    full=pd.DataFrame(full);yr=pd.DataFrame(yearly)
    full.to_csv(out/"full.csv",index=False);yr.to_csv(out/"yearly.csv",index=False);pd.DataFrame(trade_rows).to_csv(out/"trades.csv",index=False);pd.DataFrame(curves).to_csv(out/"equity.csv",index=False)
    cols=["name","rs","respect","cagr","dd","calmar","closed","winRate","meanWinner","meanLoser","winners50","winners100"]
    for cost in COSTS:
        print(f"\nFULL PERIOD | {cost*100:.1f}% costs\n"+full[full.costPct==100*cost][cols].round(2).to_string(index=False),flush=True)
    print("\nCONTINUOUS CALENDAR RETURNS | 0.5% costs\n"+yr[yr.costPct==.5].drop(columns="costPct").round(2).to_string(index=False),flush=True)
    windows=[]
    for y in range(2021,2026):
        for month in (1,7):
            start=pd.Timestamp(year=y,month=month,day=1);end=start+pd.DateOffset(years=2)-pd.Timedelta(days=1)
            if end>pd.Timestamp(f.END):continue
            days=[d for d in sessions if str(start.date())<=d<=str(end.date())]
            windows.append(("rolling_2y",str(start.date()),days,None))
    symbols=sorted({x["symbol"] for r in records.values() for x in r["ranked"]})
    sectors=sorted({x["sector"] for r in records.values() for x in r["ranked"]})
    rng=np.random.default_rng(612168)
    for frac in (.70,.85,.95):
        for i in range(args.samples):
            keep=set(rng.choice(symbols,size=round(frac*len(symbols)),replace=False).tolist())
            windows.append((f"random_{round(frac*100)}",str(i+1),sessions,keep))
    for sector in sectors:
        keep={x["symbol"] for r in records.values() for x in r["ranked"] if x["sector"]!=sector}
        windows.append(("leave_sector",sector,sessions,keep))
    # Evaluate all configurations; every availability mask is shared across strategies.
    stress=[]
    for family,label,days,keep in windows:
        for cost in COSTS[:2]:
            ms={}
            for n in weights:
                r=ordered[n] if keep is None else {d:{"marks":ordered[n][d]["marks"],"ranked":[x for x in ordered[n][d]["ranked"] if x["symbol"] in keep]} for d in days}
                ms[n]=metrics(checked(native[cost],r,days))
            for n,m in ms.items():
                stress.append(dict(family=family,scenario=label,name=n,costPct=100*cost,**m,deltaCAGR40=m["cagr"]-ms["RS40"]["cagr"],deltaDD40=m["dd"]-ms["RS40"]["dd"],deltaCAGR50=m["cagr"]-ms["RS50"]["cagr"],deltaDD50=m["dd"]-ms["RS50"]["dd"]))
        if label==windows[-1][1] or (label.isdigit() and int(label)%10==0):
            pd.DataFrame(stress).to_csv(out/"stress.partial.csv",index=False)
            print("Completed stress:",family,label,flush=True)
    s=pd.DataFrame(stress);s.to_csv(out/"stress.csv",index=False)
    for ref in (40,50):
        s[f"both{ref}"]=(s[f"deltaCAGR{ref}"]>1e-8)&(s[f"deltaDD{ref}"]>1e-8)
        s[f"higher{ref}"]=s[f"deltaCAGR{ref}"]>1e-8;s[f"lower{ref}"]=s[f"deltaDD{ref}"]>1e-8
    summary=s.groupby(["family","name","costPct"]).agg(n=("cagr","size"),medianCAGR40=("deltaCAGR40","median"),medianDD40=("deltaDD40","median"),higher40=("higher40","mean"),lower40=("lower40","mean"),both40=("both40","mean"),medianCAGR50=("deltaCAGR50","median"),medianDD50=("deltaDD50","median"),higher50=("higher50","mean"),lower50=("lower50","mean"),both50=("both50","mean")).reset_index()
    for k in ("higher40","lower40","both40","higher50","lower50","both50"):summary[k]*=100
    summary.to_csv(out/"robustness.csv",index=False)
    print("\nROBUSTNESS SUMMARY | 0.5% costs | percentage strictly improved\n"+summary[summary.costPct==.5].drop(columns="costPct").round(2).to_string(index=False),flush=True)
    manifest.update(weights={n:w.tolist() for n,w in weights.items()},costs=COSTS,seed=612168,samples=args.samples,runnerSHA256=f.sha(Path(__file__).resolve()))
    manifest["limitations"]+=["EMA respect weights change only within existing ranking tiers; eligibility, macro, base EMA exit and position rules unchanged.","Availability masks do not rebuild sector rankings, and overlapping windows are not independent observations.","Trade winner counts include completed trades only; open trades are separately exported. Full historical selection is exploratory, not an unseen holdout."]
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2))
    print("Research output:",out,flush=True);print("Production unchanged.",flush=True)
if __name__=="__main__":main()
