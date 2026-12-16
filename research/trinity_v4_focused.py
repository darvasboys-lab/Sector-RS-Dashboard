"""V4 second round: focused loss sizing, breadth and exit-order sensitivity.
Read-only inputs, no live strategy changes. All sizing changes apply to new entries."""
import argparse, inspect, json, os, sys
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import trinity_drawdown_frontier as f
import trinity_v4_protect as v4

# Ladder entries correspond to 0,1,2,3,4,5+ successive net losing trades.
BASE=(1.,1.,.75,.5,.5,.25)
CASES={
 "RS50_CONTROL":(None,(),0),
 "LOSS_EARLY":(BASE,(),0),
 "LOSS_BREADTH5":(BASE,("breadth5",),0),
 "LOSS_ATR":(BASE,("atr_mild",),0),
 "LOSS_VOL":(BASE,("vol_mild",),0),
 "LOSS_FIRST_MILD":((1.,.85,.75,.5,.5,.25),(),0),
 "LOSS_FIRST_STRONG":((1.,.75,.5,.5,.25,.25),(),0),
 "LOSS_MILDER":((1.,1.,.85,.75,.5,.5),(),0),
 "LOSS_STRONGER":((1.,1.,.5,.5,.25,.25),(),0),
 "LOSS_FLOOR50":((1.,1.,.75,.5,.5,.5),(),0),
 "LOSS_RECOVERY1":(BASE,(),1),
 "LOSS_RECOVERY2":(BASE,(),2),
 "LOSS_BREADTH_RECOVERY":(BASE,("breadth5",),2),
}
ORDERS=("native","loss_first","win_first","daily_batch")

def outcome_order(exits,pos,marks,cost,mode):
    if mode not in ("loss_first","win_first"):return list(exits)
    def losing(s):
        p=pos[s]
        return p["units"]*marks[s][0]*(1-cost/2)<p["paid"]
    return sorted(exits,key=lambda s: ((not losing(s)) if mode=="loss_first" else losing(s),s))

def update_loss(losses,outcomes,step,mode):
    if not outcomes:return losses
    if mode=="daily_batch":
        # Order-independent: any non-loss resets/reduces the prior streak,
        # then add today's losing trades. Conservative for mixed days.
        n=sum(outcomes);wins=len(outcomes)-n
        if wins:losses=max(0,losses-step*wins) if step else 0
        return losses+n
    for bad in outcomes:
        losses=losses+1 if bad else max(0,losses-step) if step else 0
    return losses

def make(tm,cost,cash,case,data,order):
    ladder,rules,step=case
    if ladder is None:return v4.make(tm,cost,cash,rules,data)
    src=inspect.getsource(tm.replay)
    scope=dict(vars(tm));scope.update(COST=cost,CASH=cash,LADDER=ladder,RULES=rules,DATA=data,STEP=step,ORDER=order,
        outcome_order=outcome_order,update_loss=update_loss,factor=v4.factor)
    patches=[
      ("rows=[];last=None","rows=[];last=None;losses=0"),
      ("        for s in list(exits):","        outcomes=[]\n        for s in outcome_order(exits,pos,marks,COST,ORDER):"),
      ("            if streak>=5:until=i+10;streak=0","            outcomes.append(net<p['paid'])\n            if streak>=5:until=i+10;streak=0"),
      ("        exits=[]\n        for s,sector,budget in pending:","        losses=update_loss(losses,outcomes,STEP,ORDER)\n        exits=[]\n        for s,sector,budget in pending:"),
      ("            budget=min(equity*(1/6 if i<until else 1/3),reserved);pending.append((s,sector,budget));sectors.add(sector);reserved-=budget",
       "            budget=min(equity*(1/3)*LADDER[min(losses,5)]*factor(RULES,DATA,d,s,pos,pending,losses),reserved)\n            if budget<=1e-9:continue\n            pending.append((s,sector,budget));sectors.add(sector);reserved-=budget")
    ]
    for a,b in patches:
        f.require(src.count(a)==1,"Native replay anchor changed: "+a)
        src=src.replace(a,b,1)
    exec(compile(src,"<V4 focused replay>","exec"),scope)
    return scope["replay"]

def tests():
    assert update_loss(2,[True,False],0,"native")==0
    assert update_loss(2,[False,True],0,"native")==1
    assert update_loss(2,[True,False],0,"daily_batch")==1
    assert update_loss(2,[False,True],0,"daily_batch")==1
    assert update_loss(5,[False],2,"native")==3
    assert update_loss(5,[],0,"native")==5
    p={"L":{"units":1,"paid":100},"W":{"units":1,"paid":100}}
    m={"L":[90,0,0],"W":[110,0,0]}
    assert outcome_order(["W","L"],p,m,.005,"loss_first")==["L","W"]
    assert outcome_order(["L","W"],p,m,.005,"win_first")==["W","L"]

def main():
    tests()
    p=argparse.ArgumentParser()
    p.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"))
    p.add_argument("--out",default=str(Path.home()/"Trinity/research"))
    args=p.parse_args()
    app=Path(args.app).resolve();os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    f.require((tm.COST,tm.CASH,tm.TRIGGER)==(.005,.06,.075),"Production rules changed")
    records,sessions,manifest,features=f.history(app,app/"prices_hlc.pkl")
    data=v4.inputs(app,records,sessions,features)
    f.require(all(f.sha(path)==digest for path,digest in manifest["inputSHA256"].items()),"Input changed during read")
    rs50={d:{"marks":records[d]["marks"],"ranked":f.reorder(records[d]["ranked"],features[d]["rank"],("rs",.5))} for d in sessions}
    old,why=tm.replay(rs50,sessions)
    f.require(not why and len(old)==len(sessions),"Native control failed")
    m=f.stats(old)
    f.require(abs(m["cagrPct"]-85.43)<.006 and abs(m["maxDDPct"]+23.48)<.006,"RS50 historical baseline changed")
    prior,why=v4.make(tm,.005,.06,("loss",),data)(rs50,sessions)
    f.require(not why,"Prior LOSS_EARLY failed")
    now,why=make(tm,.005,.06,CASES["LOSS_EARLY"],data,"native")(rs50,sessions)
    f.require(not why and now==prior,"LOSS_EARLY exact daily parity failed")
    m=f.stats(now)
    f.require(abs(m["cagrPct"]-84.62)<.006 and abs(m["maxDDPct"]+18.78)<.006,"LOSS_EARLY historical baseline changed")
    print("PASS: RS50 and LOSS_EARLY exact replay checks; streak and ordering unit tests",flush=True)
    windows={"FULL":sessions,"2025_26_FRESH":[d for d in sessions if d>="2025-01-01"]}
    for y in range(2021,2025):
        for month in (1,7):
            t=pd.Timestamp(year=y,month=month,day=1);end=t+pd.DateOffset(years=2)-pd.Timedelta(days=1)
            days=[d for d in sessions if str(t.date())<=d<=str(end.date())]
            if len(days)>200 and end<=pd.Timestamp(f.END):windows[str(t.date())]=days
    out=Path(args.out).expanduser().resolve()/("v4-focused-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    f.require(not out.is_relative_to(app),"Output inside app")
    out.mkdir(parents=True,exist_ok=False)
    manifest.update(cases=CASES,orders=ORDERS,runnerSHA256=f.sha(__file__),helperSHA256=f.sha(f.__file__),v4SHA256=f.sha(v4.__file__),
        notes=["Native order reproduces prior research; alternative ordering is a sensitivity test, not intraday fill chronology.",
        "Daily batch is a separate order-independent rule: reset or reduce prior streak on non-losses, then count losses.",
        "Recovery step reduces streak by 1 or 2 per non-losing exit, rather than immediate reset.",
        "All variants preserve RS50 rank, next-close fills, EMA20/30 and sector/slot rules. No live orders.",
        "Retrospective overlapping windows and current eligibility are not independent validation."])
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2,allow_nan=False))
    results=[]
    for cost in (.005,.01):
        for cash in (.06,0.):
            for name,case in CASES.items():
                orders=ORDERS if case[0] is not None else ("native",)
                for order in orders:
                    run=make(tm,cost,cash,case,data,order)
                    for window,days in windows.items():
                        rows,why=run(rs50,days)
                        valid=not why and len(rows)==len(days)
                        row=dict(name=name,order=order,costPct=cost*100,cashYieldPct=cash*100,window=window,valid=valid)
                        if valid:
                            row.update(v4.summary(rows))
                            if window=="FULL" and cost==.005 and cash==.06:
                                pd.DataFrame(rows,columns=["date","equity","holdings","cash"]).to_csv(out/f"equity_{name}_{order}.csv",index=False)
                        else:row["reason"]=why or "Incomplete"
                        results.append(row)
            pd.DataFrame(results).to_csv(out/"comparison.csv",index=False)
            print("Completed costs",cost,"cash yield",cash,flush=True)
    df=pd.DataFrame(results)
    standard=df[(df.window=="FULL")&(df.costPct==.5)&(df.cashYieldPct==6)&df.valid]
    cols=["name","order","cagrPct","maxDDPct","calmar","year2025","year2026","longestUnderwaterSessions"]
    print("\nSTANDARD NATIVE ORDER\n"+standard[standard.order=="native"][cols].sort_values("calmar",ascending=False).to_string(index=False,float_format=lambda x:f"{x:.2f}"),flush=True)
    print("\nSTANDARD ALTERNATIVE ORDER / BATCH\n"+standard[standard.order!="native"][cols].sort_values(["name","order"]).to_string(index=False,float_format=lambda x:f"{x:.2f}"),flush=True)
    robust=[]
    for (name,order),g in df.groupby(["name","order"]):
        if len(g)!=4*len(windows) or not g.valid.all():continue
        a=g[g.window=="FULL"]
        robust.append(dict(name=name,order=order,minFullCAGR=a.cagrPct.min(),worstDD=g.maxDDPct.min(),minWindowCAGR=g.cagrPct.min()))
    robust=pd.DataFrame(robust)
    robust.to_csv(out/"robust.csv",index=False)
    print("\nSTRESS BY RULE AND ORDER\n"+robust.sort_values("minFullCAGR",ascending=False).to_string(index=False,float_format=lambda x:f"{x:.2f}"),flush=True)
    # Exclude daily_batch here because it is an alternative rule, not an ordering permutation.
    sensitivity=robust[robust.order!="daily_batch"].groupby("name").agg(
        orders=("order","nunique"),minFullCAGR=("minFullCAGR","min"),worstDD=("worstDD","min"),minWindowCAGR=("minWindowCAGR","min")).reset_index()
    sensitivity=sensitivity[(sensitivity.orders==3)|((sensitivity.name=="RS50_CONTROL")&(sensitivity.orders==1))]
    sensitivity.to_csv(out/"order_sensitivity.csv",index=False)
    print("\nWORST ACROSS ORDERINGS AND STRESS WINDOWS\n"+sensitivity.sort_values("minFullCAGR",ascending=False).to_string(index=False,float_format=lambda x:f"{x:.2f}"),flush=True)
    print("Results:",out,flush=True)
    print("Production unchanged. No strategy promoted.",flush=True)

if __name__=="__main__":main()
