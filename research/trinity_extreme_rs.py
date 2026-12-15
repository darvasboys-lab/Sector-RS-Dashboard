"""Research-only extreme RS weights; identical native replay, matched robustness."""
import argparse, json, math, os, sys
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import trinity_drawdown_frontier as f
import trinity_ema_respect_study as e

WEIGHTS=tuple(range(40,101,5))
COSTS=(.005,.01,.015)
START="2018-02-06"
END="2026-12-11"
CUT="2020-12-07"
def extra_replay(tm,records,sessions,cost,slots=3,lag=1):
    # Independent implementation for execution and concentration stresses.
    # Parity with production at lag=1/slots=3 is mandatory.
    cash=100.;pos={};pending=[];exits={};streak=0;until=-1;rows=[];last=None;trades=[]
    for i,d in enumerate(sessions):
        r=records[d];marks=r["marks"];required=set(pos)|{x[1] for x in pending if x[0]==i}
        if any(s not in marks or not all(map(tm.good,marks[s])) for s in required):return rows,trades,"Missing held/fill mark: "+d
        if last:cash*=math.exp(math.log1p(.06)*(pd.Timestamp(d)-pd.Timestamp(last)).days/365.2425)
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
            f.require(s not in pos and sector not in {p["sector"] for p in pos.values()} and len(pos)<slots,"Pending allocation collision")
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


def metrics(rows):
    return e.metrics(rows)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"))
    p.add_argument("--prior",default=str(Path.home()/"Trinity/research/early-validation-20261216-014327"))
    p.add_argument("--samples",type=int,default=30)
    a=p.parse_args();f.require(a.samples>0,"Samples must be positive")
    app=Path(a.app).resolve();prior=Path(a.prior).resolve()
    os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    f.START=START;f.END=END
    records,sessions,manifest,features=f.history(app,app/"prices_hlc.pkl")
    f.require(len(sessions)==2184,"Unexpected session count")
    saved=pd.read_csv(prior/"equity.csv",dtype={"date":str})
    old=json.loads((prior/"inputs.json").read_text())
    manifest["priorInputMatch"]={k:old.get(k)==manifest.get(k) for k in ("inputSHA256","sourceSHA256","rankingSHA256")}
    # Native RS40 and exact existing RS reweight expression, including RS100.
    ordered={w:{d:{"marks":records[d]["marks"],"ranked":records[d]["ranked"] if w==40 else f.reorder(records[d]["ranked"],features[d]["rank"],("rs",w/100))} for d in sessions} for w in WEIGHTS}
    native={c:f.make_replay(tm,c,.06,1.,"FIXED",features,modified=False) for c in COSTS}
    for w in (40,45,50):
        for cost in COSTS:
            rows=e.checked(native[cost],ordered[w],sessions)
            q=saved[(saved.window=="FULL_CONTINUOUS")&(saved.name=="RS"+str(w))&np.isclose(saved.costPct,100*cost)].sort_values("date")
            f.require(q.date.tolist()==[r[0] for r in rows] and np.allclose(q.equity,np.array([r[1] for r in rows])*f.CAPITAL/100,rtol=1e-10,atol=1e-7),"Previous daily equity mismatch RS"+str(w))
    print("PASS: all 9 extended RS40/45/50 daily equity controls",flush=True)
    out=Path.home()/"Trinity/research"/("extreme-rs-"+datetime.now().strftime("%Y%m%d-%H%M%S"));out.mkdir(parents=True,exist_ok=False)
    windows={"FULL":sessions,"EARLY":[d for d in sessions if d<CUT],"ORIGINAL":[d for d in sessions if d>=CUT]}
    full=[];annual=[];trade=[];curves=[];delay=[]
    for label,days in windows.items():
        for cost in COSTS:
            for w in WEIGHTS:
                run,tr=e.instrument(tm,cost);rows=e.checked(run,ordered[w],days)
                f.require(rows==e.checked(native[cost],ordered[w],days),"Instrumented parity failed")
                m=metrics(rows)
                ts=e.trade_stats(tr) if tr else {}
                full.append(dict(window=label,weight=w,costPct=100*cost,**m,**ts))
                annual.extend(dict(window=label,weight=w,costPct=100*cost,year=y,returnPct=v) for y,v in e.annual(rows).items())
                if label=="FULL":
                    trade.extend(dict(weight=w,costPct=100*cost,**t) for t in tr)
                    curves.extend(dict(weight=w,costPct=100*cost,date=d,equity=v*f.CAPITAL/100,cash=c*f.CAPITAL/100) for d,v,_,c in rows)
                if cost in COSTS[:2]:
                    chk,_,why=extra_replay(tm,ordered[w],days,cost,lag=1)
                    f.require(not why and chk==rows,"Independent execution parity failed")
                    rr,_,why=extra_replay(tm,ordered[w],days,cost,lag=2)
                    ok=not why and len(rr)==len(days)
                    delay.append(dict(window=label,weight=w,costPct=100*cost,valid=ok,reason=why,**(metrics(rr) if ok else {})))
    tab=pd.DataFrame(full);yr=pd.DataFrame(annual);dt=pd.DataFrame(delay)
    tab.to_csv(out/"full.csv",index=False);yr.to_csv(out/"annual.csv",index=False)
    pd.DataFrame(trade).to_csv(out/"trades.csv",index=False);pd.DataFrame(curves).to_csv(out/"equity.csv",index=False);dt.to_csv(out/"execution_delay.csv",index=False)
    cols=["weight","cagr","dd","calmar","closed","winRate","meanWinner","meanLoser","winners50","winners100"]
    for label in windows:
        for cost in COSTS:
            print(f"\n{label} | {cost*100:.1f}% COST\n"+tab[(tab.window==label)&np.isclose(tab.costPct,100*cost)][cols].round(2).to_string(index=False),flush=True)
    print("\nFULL CONTINUOUS ANNUAL RETURNS | .5% COST\n"+yr[(yr.window=="FULL")&(yr.costPct==.5)].pivot(index="weight",columns="year",values="returnPct").round(2).to_string(),flush=True)
    print("\nEXTRA SESSION EXECUTION DELAY\n"+dt[["window","weight","costPct","valid","cagr","dd"]].round(2).to_string(index=False),flush=True)
    rng=np.random.default_rng(612170)
    symbols=sorted({x["symbol"] for r in records.values() for x in r["ranked"]})
    sectors=sorted({x["sector"] for r in records.values() for x in r["ranked"]})
    masks=[]
    for frac in (.70,.85,.95):
        for i in range(a.samples):
            keep=set(rng.choice(symbols,size=round(frac*len(symbols)),replace=False).tolist())
            masks.append((f"random_{int(frac*100)}",str(i+1),sessions,keep))
    for sector in sectors:
        masks.append(("leave_sector",sector,sessions,{x["symbol"] for r in records.values() for x in r["ranked"] if x["sector"]!=sector}))
    for y in range(2019,2026):
        for month in (1,7):
            start=pd.Timestamp(year=y,month=month,day=1);end=start+pd.DateOffset(years=2)-pd.Timedelta(days=1)
            if end>pd.Timestamp(END):continue
            days=[d for d in sessions if str(start.date())<=d<=str(end.date())]
            masks.append(("rolling_2y",str(start.date()),days,None))
    for label,removed in (("no_CUPID",{"CUPID"}),("no_POWERMECH",{"POWERMECH"}),("no_both",{"CUPID","POWERMECH"}),("no_top6",{"CUPID","POWERMECH","APOLLO","MIDHANI","LTF","CARTRADE"})):
        masks.append(("known_contributor_exclusion",label,sessions,set(symbols)-removed))
    stress=[]
    for k,(family,label,days,keep) in enumerate(masks,1):
        for cost in COSTS[:2]:
            ms={}
            for w in WEIGHTS:
                r=ordered[w] if keep is None else {d:{"marks":ordered[w][d]["marks"],"ranked":[x for x in ordered[w][d]["ranked"] if x["symbol"] in keep]} for d in days}
                rows,why=native[cost](r,days)
                ms[w]=(metrics(rows) if not why and len(rows)==len(days) else None,why)
            for w,(m,why) in ms.items():
                row=dict(family=family,scenario=label,weight=w,costPct=100*cost,valid=m is not None,reason=why)
                if m:
                    row.update(m)
                    for ref in (40,50):
                        b=ms[ref][0]
                        if b:row.update({f"deltaCAGR{ref}":m["cagr"]-b["cagr"],f"deltaDD{ref}":m["dd"]-b["dd"]})
                stress.append(row)
        if k%20==0 or k==len(masks):
            pd.DataFrame(stress).to_csv(out/"stress.partial.csv",index=False);print("Stress scenarios:",k,"/",len(masks),flush=True)
    st=pd.DataFrame(stress);st.to_csv(out/"stress.csv",index=False)
    summary=[]
    for (fam,w,cost),g in st.groupby(["family","weight","costPct"]):
        row=dict(family=fam,weight=w,costPct=cost,scenarios=len(g))
        for ref in (40,50):
            q=g.dropna(subset=[f"deltaCAGR{ref}",f"deltaDD{ref}"])
            x=q[f"deltaCAGR{ref}"];y=q[f"deltaDD{ref}"]
            row.update({f"valid{ref}":len(q),f"medianCAGR{ref}":x.median(),f"medianDD{ref}":y.median(),
                 f"higher{ref}":100*(x>1e-8).mean(),f"lower{ref}":100*(y>1e-8).mean(),f"both{ref}":100*((x>1e-8)&(y>1e-8)).mean()})
        summary.append(row)
    sm=pd.DataFrame(summary);sm.to_csv(out/"robustness.csv",index=False)
    print("\nMATCHED ROBUSTNESS | 0.5% COST\n"+sm[sm.costPct==.5].drop(columns="costPct").round(2).to_string(index=False),flush=True)
    print("\nKNOWN CONTRIBUTOR EXCLUSIONS | 0.5% COST\n"+st[(st.family=="known_contributor_exclusion")&(st.costPct==.5)][["scenario","weight","valid","cagr","dd","deltaCAGR40","deltaCAGR50"]].round(2).to_string(index=False),flush=True)
    manifest.update(weights={str(w):[w/100,.25*(1-w/100)/.6,.20*(1-w/100)/.6,.15*(1-w/100)/.6] for w in WEIGHTS},costs=COSTS,seed=612170,samples=a.samples)
    manifest["limitations"]+=["RS100 still retains tiers, eligibility, macro and tie breakers; not a raw highest-RS strategy.","Availability masks keep original scanner scores; not independent rebuilt universes.","Known contributor exclusions selected from earlier RS50 research; not comprehensive winner attribution for other weights.","Early interval previously inspected for RS40/45/50, and current eligibility bias persists; no untouched prospective sample.","Extra-lag fills both buys and sells two sessions after signal, holding pending reservations; independently verified one-session parity."]
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2))
    print("Research output:",out,flush=True);print("Production unchanged.",flush=True)
if __name__=="__main__":main()
