"""Research-only exact V2 vs RS50 attribution. Run alongside pinned frontier helper."""
import argparse, inspect, json, math, os, sys
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
import trinity_drawdown_frontier as f

def instrument(tm, records, sessions, features, weight, cost):
    # Ranking changes only; all execution and accounting is native replay.
    ordered={d:{"marks":records[d]["marks"],"ranked":f.reorder(records[d]["ranked"],features[d]["rank"],("rs",weight/100)) if weight!=40 else records[d]["ranked"]} for d in sessions}
    src=inspect.getsource(tm.replay)
    patches=[
      ("rows=[];last=None","rows=[];last=None;previous_marks={};previous_equity=100.;selection={};open_trades={}"),
      ("        if last:cash*=", "        cash_before=cash;flows={}\n        if last:cash*="),
      ("        last=d;sold=set()", "        interest=cash-cash_before\n        last=d;sold=set()"),
      ("            if streak>=5:until=i+10;streak=0", """            flows[s]=flows.get(s,0.)+net
            tr=open_trades.pop(s)
            tr.update(exitDate=d,exitPrice=marks[s][0],proceeds=net,netPct=100*(net/tr["paid"]-1),pnl=net-tr["paid"],status="CLOSED")
            TRADES.append(tr)
            if streak>=5:until=i+10;streak=0"""),
      ("        pending=[]\n        for s,p in pos.items():", """            if budget>0:
                flows[s]=flows.get(s,0.)-budget
                tr=dict(selection[s]);tr.update(symbol=s,sector=sector,entryDate=d,entryPrice=v,paid=budget,status="OPEN")
                open_trades[s]=tr
        pending=[]
        for s,p in pos.items():"""),
      ("            if v<(e30 if p['slow'] else e20):exits.append(s)", """            if v<(e30 if p['slow'] else e20):
                exits.append(s)
                open_trades[s].update(exitSignal=d,exitReason="EMA30" if p["slow"] else "EMA20")"""),
      ("        sectors={p['sector'] for p in pos.values()};reserved=cash", """        current_marks={s:p["units"]*marks[s][0]*(1-COST/2) for s,p in pos.items()}
        contrib={s:current_marks.get(s,0.)-previous_marks.get(s,0.)+flows.get(s,0.) for s in sorted(set(current_marks)|set(previous_marks)|set(flows))}
        change=equity-previous_equity
        if abs(sum(contrib.values())+interest-change)>1e-8*max(1.,equity):
            raise RuntimeError("Attribution failed to reconcile "+d)
        day_ret=change/previous_equity
        scale=math.log1p(day_ret)/day_ret if day_ret else 1.
        for s,v in contrib.items():
            ATTR.append(dict(date=d,symbol=s,pnlUnits=v,returnPP=100*v/previous_equity,logReturn=scale*v/previous_equity))
        ATTR.append(dict(date=d,symbol="__CASH_INTEREST__",pnlUnits=interest,returnPP=100*interest/previous_equity,logReturn=scale*interest/previous_equity))
        previous_marks=current_marks;previous_equity=equity
        sectors={p['sector'] for p in pos.values()};reserved=cash"""),
      ("            budget=min(equity*(1/6 if i<until else 1/3),reserved);pending.append((s,sector,budget));sectors.add(sector);reserved-=budget", """            budget=min(equity*(1/6 if i<until else 1/3),reserved);pending.append((s,sector,budget));sectors.add(sector);reserved-=budget
            selection[s]=rank_info(d,s)
            selection[s]["signalDate"]=d
            selection[s]["signalBudget"]=budget"""),
      ("    return rows,''", """    for s,tr in open_trades.items():
        value=previous_marks[s]
        tr.update(markDate=sessions[-1],markValue=value,netPct=100*(value/tr["paid"]-1),pnl=value-tr["paid"])
        TRADES.append(tr)
    return rows,''""")]
    rank40={d:{x["symbol"]:i+1 for i,x in enumerate(records[d]["ranked"])} for d in sessions}
    rank50={d:{x["symbol"]:i+1 for i,x in enumerate(f.reorder(records[d]["ranked"],features[d]["rank"],("rs",.5)))} for d in sessions}
    def rank_info(d,s):
        rr=features[d]["rank"][s];p=rr["reason"]["parts"]
        return dict(rank40=rank40[d][s],rank50=rank50[d][s],state=rr["state"],rs=rr["rs"],priority40=rr["priority"],
            priority50=float(np.clip(p["rs"]/.4*.5+(p["peers"]+p["respect"]+p["stability"])/.6*.5+p["macro"],0,100)))
    for a,b in patches:
        f.require(src.count(a)==1,"Replay anchor changed: "+a)
        src=src.replace(a,b,1)
    attr=[];trades=[]
    scope=dict(vars(tm));scope.update(COST=cost,CASH=.06,ATTR=attr,TRADES=trades,rank_info=rank_info)
    exec(compile(src,"<attribution replay>","exec"),scope)
    rows,why=scope["replay"](ordered,sessions)
    f.require(not why and len(rows)==len(sessions),"Replay failed: "+why)
    native=f.make_replay(tm,cost,.06,1.,"FIXED",features,modified=False)
    control,why=native(ordered,sessions)
    f.require(not why and rows==control,"Exact native replay parity failed")
    a=pd.DataFrame(attr);a["year"]=a.date.str[:4].astype(int)
    f.require(abs(a.logReturn.sum()-math.log(rows[-1][1]/100))<1e-9,"Log return reconciliation failed")
    t=pd.DataFrame(trades)
    a["strategy"]="RS"+str(weight);t["strategy"]="RS"+str(weight)
    return rows,a,t,ordered

def returns(rows):
    e=pd.Series([r[1] for r in rows],index=pd.to_datetime([r[0] for r in rows]))
    y=e.groupby(e.index.year).last()
    return 100*(y/y.shift().fillna(100)-1)

def check_saved(rows,ref,weight):
    e=ref[(ref.name==f"RS{weight}_100_FIXED")&(ref.costPct==.5)&(ref.cashYieldPct==6)].sort_values("date")
    f.require(len(e)==len(rows),"Prior equity length mismatch")
    f.require(e.date.tolist()==[r[0] for r in rows],"Prior equity dates mismatch")
    f.require(np.allclose(e.equity.to_numpy(),np.array([r[1] for r in rows])*f.CAPITAL/100,rtol=1e-10,atol=1e-7),"Prior daily equity mismatch")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"))
    p.add_argument("--prior",default=str(Path.home()/"Trinity/research/drawdown-frontier-20261215-233724"))
    args=p.parse_args();app=Path(args.app).resolve();prior=Path(args.prior).resolve()
    os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    records,sessions,manifest,features=f.history(app,app/"prices_hlc.pkl")
    old=json.loads((prior/"inputs.json").read_text())
    # Require exactly the same data and scanner as the annual results.
    for key in ("inputSHA256","sourceSHA256","rankingSHA256"):
        f.require(old[key]==manifest[key],"Prior fingerprint changed: "+key)
    saved=pd.read_csv(prior/"full_equity.csv",usecols=["name","costPct","cashYieldPct","date","equity"],dtype={"date":str})
    all_a=[];all_t=[];annual={};ordered={};rows_by={}
    for w in (40,50):
        rows,a,t,o=instrument(tm,records,sessions,features,w,.005)
        check_saved(rows,saved,w)
        rows_by[w]=rows;all_a.append(a);all_t.append(t);annual[w]=returns(rows);ordered[w]=o
        print("PASS: RS"+str(w)+" exact native and saved daily equity parity",flush=True)
    a=pd.concat(all_a,ignore_index=True);t=pd.concat(all_t,ignore_index=True)
    out=Path.home()/"Trinity/research"/("rs50-attribution-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True,exist_ok=False)
    a.to_csv(out/"daily_attribution.csv",index=False);t.to_csv(out/"trades.csv",index=False)
    z=a.groupby(["year","symbol","strategy"]).logReturn.sum().unstack(fill_value=0).reindex(columns=["RS40","RS50"],fill_value=0)
    z["deltaLogPP"]=100*(z.RS50-z.RS40);z["RS40LogPP"]=100*z.RS40;z["RS50LogPP"]=100*z.RS50
    z=z[["RS40LogPP","RS50LogPP","deltaLogPP"]].reset_index()
    z.to_csv(out/"year_stock_attribution.csv",index=False)
    annual_df=pd.DataFrame({"RS40":annual[40],"RS50":annual[50]})
    annual_df["advantagePP"]=annual_df.RS50-annual_df.RS40
    annual_df["logAdvantagePP"]=100*np.log((1+annual_df.RS50/100)/(1+annual_df.RS40/100))
    f.require(np.allclose(z.groupby("year").deltaLogPP.sum().reindex(annual_df.index),annual_df.logAdvantagePP,atol=1e-8),"Annual attribution mismatch")
    annual_df.to_csv(out/"annual.csv")
    print("\nANNUAL RETURNS AND EXACT LOG ADVANTAGE\n"+annual_df.round(2).to_string(),flush=True)
    positives={}
    for y in (2023,2025):
        focus=z[(z.year==y)&(z.symbol!="__CASH_INTEREST__")].sort_values("deltaLogPP",ascending=False)
        positives[y]=focus[focus.deltaLogPP>0].symbol.tolist()
        print(f"\n{y}: TOP POSITIVE STOCK CONTRIBUTIONS (log-return percentage points)\n"+focus.head(12).round(3).to_string(index=False),flush=True)
        print(f"\n{y}: TOP NEGATIVE STOCK CONTRIBUTIONS\n"+focus.tail(8).sort_values("deltaLogPP").round(3).to_string(index=False),flush=True)
        chosen=set(focus.head(8).symbol)|set(focus.tail(4).symbol)
        sel=t[(t.symbol.isin(chosen))&(t.entryDate<=f"{y}-12-31")&((t.exitDate.fillna(sessions[-1]))>=f"{y}-01-01")]
        cols=["strategy","symbol","signalDate","rank40","rank50","entryDate","exitDate","netPct","exitReason","status"]
        print(f"\n{y}: TRADES OVERLAPPING YEAR FOR LEADING CONTRIBUTORS (netPct is whole trade)\n"+sel[cols].sort_values(["symbol","entryDate","strategy"]).round(2).to_string(index=False),flush=True)
    print("\nFULL PERIOD TRADE STATISTICS (closed trades only)",flush=True)
    for w in (40,50):
        q=t[(t.strategy==f"RS{w}")&(t.status=="CLOSED")]
        win=q.netPct>0
        print(f"RS{w}: trades={len(q)}, winRate={100*win.mean():.2f}%, meanWinner={q.loc[win,'netPct'].mean():.2f}%, meanLoser={q.loc[~win,'netPct'].mean():.2f}%, medianTrade={q.netPct.median():.2f}%",flush=True)
    # Symmetric, whole-period candidate exclusions; native ranks remain frozen.
    # This is a counterfactual availability test, not a causal decomposition or rebuilt scanner.
    scenarios={"BASELINE":set()}
    for y in (2023,2025):
        for n in (1,3,5,10):scenarios[f"{y}_TOP{n}"]=set(positives[y][:n])
    for n in (1,3,5,10):scenarios[f"UNION_TOP{n}"]=set(positives[2023][:n])|set(positives[2025][:n])
    results=[]
    for scenario,removed in scenarios.items():
        for cost in (.005,.01):
            tmp={}
            for w in (40,50):
                r={d:{"marks":ordered[w][d]["marks"],"ranked":[x for x in ordered[w][d]["ranked"] if x["symbol"] not in removed]} for d in sessions}
                run=f.make_replay(tm,cost,.06,1.,"FIXED",features,modified=False)
                rr,why=run(r,sessions);f.require(not why and len(rr)==len(sessions),"Exclusion replay failed "+scenario+why)
                tmp[w]=(f.stats(rr),returns(rr))
            m,b=tmp[40];n,c=tmp[50]
            results.append(dict(scenario=scenario,removed=" ".join(sorted(removed)),costPct=100*cost,
                cagr40=m["cagrPct"],cagr50=n["cagrPct"],deltaCAGR=n["cagrPct"]-m["cagrPct"],
                dd40=m["maxDDPct"],dd50=n["maxDDPct"],deltaDD=n["maxDDPct"]-m["maxDDPct"],
                return40_2023=b[2023],return50_2023=c[2023],delta2023=c[2023]-b[2023],
                return40_2025=b[2025],return50_2025=c[2025],delta2025=c[2025]-b[2025]))
    stress=pd.DataFrame(results);stress.to_csv(out/"exclusion_stress.csv",index=False)
    print("\nMATCHED EXCLUSIONS (both portfolios; frozen scanner/ranks)\n"+stress.drop(columns=["removed"]).round(2).to_string(index=False),flush=True)
    print("\nREMOVED STOCKS\n"+stress[stress.costPct==.5][["scenario","removed"]].to_string(index=False),flush=True)
    manifest["limitations"]+=["Daily log-return contribution allocated proportionally to same-day P&L; sums exactly but is accounting attribution, not a causal stock-selection effect.",
        "Exclusions are symmetric ex-post removal from existing ranked candidate lists, not independent rebuilt universes. They assess sensitivity, not out-of-sample proof.",
        "Trade returns include full holding period; calendar attribution includes open holdings and trading costs, cash separately. No forced sale on December 31."]
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2))
    print("Research output:",out,flush=True)
    print("Production unchanged.",flush=True)
if __name__=="__main__":main()
