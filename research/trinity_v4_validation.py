"""Frozen V4 validation: independent replay, execution lag, exclusions and drawdown attribution."""
import argparse, json, math, os, sys
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
import trinity_drawdown_frontier as f
import trinity_v4_protect as v4
import trinity_v4_focused as focused

NAMES=("RS50_CONTROL","LOSS_EARLY","LOSS_STRONGER","LOSS_BREADTH5")

def replay(tm,records,days,data,name,cost=.005,cy=.06,lag=1):
    ladder,rules,step=focused.CASES[name]
    cash=100.;pos={};pending=[];exits={};streak=0;until=-1;losses=0
    rows=[];trades=[];attr=[];last=None;prev_marks={};prev_eq=100.
    for i,d in enumerate(days):
        r=records[d];marks=r["marks"]
        required=set(pos)|{x[1] for x in pending if x[0]==i}
        if any(s not in marks or not all(map(tm.good,marks[s])) for s in required):
            return rows,trades,attr,"Missing held/fill mark "+d
        before=cash;flows={};outcomes=[]
        if last:cash*=math.exp(math.log1p(cy)*(pd.Timestamp(d)-pd.Timestamp(last)).days/365.2425)
        interest=cash-before;last=d
        for s,(due,signal) in list(exits.items()):
            if due!=i:continue
            p=pos.pop(s);net=p["units"]*marks[s][0]*(1-cost/2)
            cash+=net;del exits[s];flows[s]=flows.get(s,0.)+net
            bad=net<p["paid"];outcomes.append(bad)
            streak=streak+1 if bad else 0
            if streak>=5:until=i+10;streak=0
            trades.append(dict(symbol=s,entryDate=p["entry_date"],exitSignal=signal,exitDate=d,paid=p["paid"],value=net,pnl=net-p["paid"],status="CLOSED"))
        losses=focused.update_loss(losses,outcomes,step,"daily_batch")
        later=[]
        for due,s,sector,budget in pending:
            if due!=i:later.append((due,s,sector,budget));continue
            f.require(s not in pos and sector not in {p["sector"] for p in pos.values()} and len(pos)<3,"Allocation collision")
            budget=min(cash,budget);v=marks[s][0]
            if budget>0:
                pos[s]=dict(sector=sector,paid=budget,units=budget/(v*(1+cost/2)),entry=v,slow=False,entry_date=d)
                cash-=budget;flows[s]=flows.get(s,0.)-budget
        pending=later
        for s,p in pos.items():
            v,e20,e30=marks[s];p["slow"]=p["slow"] or v>=p["entry"]*(1+tm.TRIGGER)
            if s not in exits and v<(e30 if p["slow"] else e20):exits[s]=(i+lag,d)
        current={s:p["units"]*marks[s][0]*(1-cost/2) for s,p in pos.items()}
        eq=cash+sum(current.values());rows.append([d,eq,sorted(pos),cash])
        contrib={s:current.get(s,0.)-prev_marks.get(s,0.)+flows.get(s,0.) for s in sorted(set(current)|set(prev_marks)|set(flows))}
        contrib["__CASH_INTEREST__"]=interest
        change=eq-prev_eq
        f.require(abs(sum(contrib.values())-change)<1e-8*max(1.,eq),"Attribution reconciliation failed "+d)
        ret=change/prev_eq;scale=math.log1p(ret)/ret if ret else 1.
        for s,v in contrib.items():attr.append((d,s,v,scale*v/prev_eq))
        prev_eq=eq;prev_marks=current
        sectors={p["sector"] for p in pos.values()}|{x[2] for x in pending}
        reserved=cash-sum(x[3] for x in pending)
        for x in r["ranked"]:
            if len(pos)+len(pending)>=3 or reserved<=1e-9:break
            s,sector=x["symbol"],x["sector"]
            if s in pos or sector in sectors or s not in marks:continue
            if ladder is None:weight=1/6 if i<until else 1/3
            else:
                weight=(1/3)*ladder[min(losses,5)]*v4.factor(rules,data,d,s,pos,[(p[1],p[2],p[3]) for p in pending],losses)
            budget=min(eq*weight,reserved)
            if budget<=1e-9:continue
            pending.append((i+lag,s,sector,budget));sectors.add(sector);reserved-=budget
    for s,p in pos.items():
        val=prev_marks[s]
        trades.append(dict(symbol=s,entryDate=p["entry_date"],exitSignal=exits.get(s,(None,None))[1],exitDate=days[-1],paid=p["paid"],value=val,pnl=val-p["paid"],status="OPEN_MARK"))
    return rows,trades,attr,""

def evaluate(tm,records,days,data,name,cost=.005,cy=.06,lag=1):
    rows,t,a,why=replay(tm,records,days,data,name,cost,cy,lag)
    if why or len(rows)!=len(days):return dict(valid=False,reason=why or "Incomplete"),rows,t,a
    return dict(valid=True,**v4.summary(rows)),rows,t,a

def ranks(records,features):
    return {d:{"marks":r["marks"],"ranked":f.reorder(r["ranked"],features[d]["rank"],("rs",.5))} for d,r in records.items()}

def restrict(records,excluded):
    return {d:{"marks":r["marks"],"ranked":[x for x in r["ranked"] if x["symbol"] not in excluded]} for d,r in records.items()}

def drawdown(rows,attr):
    eq=np.array([100.]+[r[1] for r in rows]);p=np.maximum.accumulate(eq)
    low=int(np.argmin(eq/p-1));peak=int(np.argmax(eq[:low+1]))
    dates=[r[0] for r in rows]
    z=pd.DataFrame(attr,columns=["date","symbol","pnl","logReturn"])
    q=z[z.date.isin(dates[peak:low])].groupby("symbol").pnl.sum().sort_values()
    f.require(abs(q.sum()-(eq[low]-eq[peak]))<1e-8*max(1.,eq[peak]),"DD attribution mismatch")
    return dict(peak=dates[peak-1] if peak else "INITIAL",trough=dates[low-1] if low else "INITIAL",dd=100*(eq[low]/eq[peak]-1)),100*q/eq[peak]

def main():
    p=argparse.ArgumentParser();p.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"))
    p.add_argument("--prior",default=str(Path.home()/"Trinity/research/v4-focused-20261216-132500"))
    args=p.parse_args();app=Path(args.app).resolve();prior=Path(args.prior).resolve()
    os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    records,days,manifest,features=f.history(app,app/"prices_hlc.pkl")
    old=json.loads((prior/"inputs.json").read_text())
    for k in ("inputSHA256","sourceSHA256","rankingSHA256"):
        f.require(manifest[k]==old[k],"Frozen input mismatch: "+k)
    data=v4.inputs(app,records,days,features)
    f.require(all(f.sha(p)==h for p,h in manifest["inputSHA256"].items()),"Inputs changed during read")
    ordered=ranks(records,features)
    out=Path.home()/"Trinity/research"/("v4-validation-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True,exist_ok=False)
    baseline={};contributions={};results=[]
    for name in NAMES:
        m,rows,t,a=evaluate(tm,ordered,days,data,name)
        f.require(m["valid"],str(m))
        control,why=focused.make(tm,.005,.06,focused.CASES[name],data,"daily_batch")(ordered,days)
        f.require(not why and len(control)==len(rows),"Control incomplete "+name)
        f.require(all(x[0]==y[0] and x[2]==y[2] and np.allclose([x[1],x[3]],[y[1],y[3]],rtol=1e-12,atol=1e-10) for x,y in zip(rows,control)),"Independent daily parity failed "+name)
        order="native" if name=="RS50_CONTROL" else "daily_batch"
        saved=pd.read_csv(prior/f"equity_{name}_{order}.csv",dtype={"date":str})
        f.require(saved.date.tolist()==days and np.allclose(saved.equity,[r[1] for r in rows],rtol=1e-12,atol=1e-10),"Saved equity mismatch "+name)
        baseline[name]=m
        a=pd.DataFrame(a,columns=["date","symbol","pnl","logReturn"])
        f.require(abs(a.logReturn.sum()-math.log(rows[-1][1]/100))<1e-9,"Full attribution mismatch")
        a.to_csv(out/f"daily_{name}.csv",index=False)
        pd.DataFrame(t).to_csv(out/f"trades_{name}.csv",index=False)
        contributions[name]=a[a.symbol!="__CASH_INTEREST__"].groupby("symbol").logReturn.sum()
        dd,by=drawdown(rows,a.itertuples(index=False,name=None))
        by.rename("contributionPP").to_csv(out/f"drawdown_{name}.csv")
        print("PASS: independent and saved equity parity",name,flush=True)
        print("MAX DD",name,dd,"\n"+by.head(10).round(3).to_string(),flush=True)
    # Same excluded symbols across all candidates, chosen from baseline and V4 leaders.
    scenarios={"BASELINE":set()}
    for n in (1,3,5):
        scenarios["TOP"+str(n)+"_UNION"]=set().union(*(set(v.nlargest(n).index) for v in contributions.values()))
    symbols=sorted({x["symbol"] for r in ordered.values() for x in r["ranked"]})
    for seed in (17,41,97):
        rng=np.random.default_rng(seed)
        scenarios["DROP20_SEED"+str(seed)]=set(rng.choice(symbols,size=round(len(symbols)*.2),replace=False))
    for name in NAMES:
        for scenario,excluded in scenarios.items():
            rr=restrict(ordered,excluded)
            for cost in (.005,.01):
                for cy in (0.,.06):
                    for lag in ((1,2,3) if scenario=="BASELINE" else (1,)):
                        m,_,_,_=evaluate(tm,rr,days,data,name,cost,cy,lag)
                        results.append(dict(name=name,scenario=scenario,costPct=cost*100,cashYieldPct=cy*100,lag=lag,**m))
        print("Completed sensitivity",name,flush=True)
    df=pd.DataFrame(results);df.to_csv(out/"stress.csv",index=False)
    cols=["name","scenario","lag","costPct","cashYieldPct","cagrPct","maxDDPct","calmar"]
    print("\nEXECUTION DELAY / COST / CASH\n"+df[(df.scenario=="BASELINE")&df.valid][cols].round(2).to_string(index=False),flush=True)
    print("\nSYMMETRIC EXCLUSION STRESS (standard costs)\n"+df[(df.scenario!="BASELINE")&(df.costPct==.5)&(df.cashYieldPct==6)&df.valid][cols].round(2).to_string(index=False),flush=True)
    invalid=df.loc[~df.valid].reindex(columns=["name","scenario","lag","costPct","cashYieldPct","reason"])
    print("\nINVALID RUNS\n"+("NONE" if invalid.empty else invalid.to_string(index=False)),flush=True)
    print(f"Replay count: {len(df)} | Valid: {int(df.valid.sum())} | Invalid: {len(invalid)}",flush=True)
    manifest.update(scenarios={k:sorted(v) for k,v in scenarios.items()},runnerSHA256=f.sha(__file__),
        notes=["Same frozen data as Round 2, not independent universe validation.",
        "Exclusion tests remove candidates from frozen ranking only; no scanner or breadth rebuild.",
        "2/3 close lags preserve pending reservations and first exit latch; no same-close fills.",
        "Attribution is exact accounting contribution, not causal stock selection effect."])
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2))
    print("Results:",out,flush=True)

if __name__=="__main__":main()
