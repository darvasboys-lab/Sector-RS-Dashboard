"""Frozen-parameter earlier-period validation; all production data read only."""
import argparse, json, os, sys, math
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import trinity_drawdown_frontier as f

WEIGHTS={"RS40":(.40,.25,.20,.15),"RS45":(.45,.25*11/12,.20*11/12,.15*11/12),
         "RS50":(.50,.25*5/6,.20*5/6,.15*5/6),"RS40_EMA40":(.40,.125,.40,.075)}
BASE=np.array(WEIGHTS["RS40"])
END="2026-12-11"
CONTROL_START="2020-12-07"
COSTS=(.005,.01,.015)

def reorder(name,w,records,features,days):
    out={}
    for d in days:
        r=records[d];info=features[d]["rank"]
        if name=="RS40":rank=r["ranked"]
        elif name in ("RS45","RS50"):rank=f.reorder(r["ranked"],info,("rs",w[0]))
        else:
            def key(x):
                a=info[x["symbol"]];p=a["reason"]["parts"]
                raw=np.array([p[k] for k in ("rs","peers","respect","stability")])/BASE
                priority=float(np.clip(np.dot(raw,w)+p["macro"],0,100))
                return (f.tier(a),-priority,-a["reason"]["score"],-a["rs"],a["symbol"])
            rank=sorted(r["ranked"],key=key)
        out[d]={"ranked":rank,"marks":r["marks"]}
    return out

def calc(rows):
    e=np.array([100.]+[r[1] for r in rows],float)
    f.require((e>0).all() and np.isfinite(e).all(),"Invalid equity")
    dd=100*(e/np.maximum.accumulate(e)-1)
    yrs=(pd.Timestamp(rows[-1][0])-pd.Timestamp(rows[0][0])).days/365.2425
    cagr=100*((e[-1]/100)**(1/yrs)-1) if yrs>0 else float("nan")
    return dict(totalReturn=100*(e[-1]/100-1),cagr=cagr,maxDD=float(dd.min()),calmar=cagr/-dd.min() if dd.min()<0 else None,finalCapital=e[-1]*f.CAPITAL/100)

def annual(rows):
    e=pd.Series([r[1] for r in rows],index=pd.to_datetime([r[0] for r in rows]))
    last=e.groupby(e.index.year).last()
    return 100*(last/last.shift().fillna(100)-1)

def main():
    p=argparse.ArgumentParser();p.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"));p.add_argument("--prior",default=str(Path.home()/"Trinity/research/drawdown-frontier-20261215-233724"));args=p.parse_args()
    app=Path(args.app).resolve();prior=Path(args.prior).resolve();os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    from recommendation_journal import read_js,macro_snapshot
    cache=app/"prices_hlc.pkl"
    dates=pd.read_pickle(cache)["close"].sort_index().index
    eligible_dates=dates[(dates>=dates[0]+pd.Timedelta(days=400)) & (np.arange(len(dates))>=252)]
    f.require(len(eligible_dates)>0,"Insufficient warmup")
    start=str(eligible_dates[0].date());del dates,eligible_dates
    f.require(start<CONTROL_START,"No earlier validation interval")
    f.START=start;f.END=END
    print("Frozen earlier test:",start,"through last session before",CONTROL_START,flush=True)
    records,sessions,manifest,features=f.history(app,cache)
    earlier=[d for d in sessions if d<CONTROL_START];control=[d for d in sessions if d>=CONTROL_START]
    f.require(len(earlier)>250 and control[0]==CONTROL_START,"Earlier or control date coverage insufficient")
    macro=read_js("macro_data.js","MACRO_DATA")
    coverage={}
    for y in sorted({d[:4] for d in sessions}):
        days=[d for d in sessions if d.startswith(y)]
        snaps=[macro_snapshot(d,macro) for d in days]
        coverage[y]={"sessions":len(days),"anyMacro":sum(bool(s) for s in snaps),"perSeries":{k:sum(k in s for s in snaps) for k in (macro or {}).get("series",{})}}
    print("Macro coverage (missing data receives existing neutral contribution):",json.dumps(coverage),flush=True)
    old=json.loads((prior/"inputs.json").read_text())
    manifest["priorInputMatch"]={k:old.get(k)==manifest.get(k) for k in ("inputSHA256","sourceSHA256","rankingSHA256")}
    # Expanded ranking period necessarily changes its hash; compare overlapping daily equity instead.
    ref=pd.read_csv(prior/"full_equity.csv",usecols=["name","costPct","cashYieldPct","date","equity"],dtype={"date":str})
    ordered={n:reorder(n,w,records,features,sessions) for n,w in WEIGHTS.items()}
    windows={"EARLY_INDEPENDENT":earlier,"ORIGINAL_CONTROL":control,"FULL_CONTINUOUS":sessions,
       "2018_2019":[d for d in earlier if d<"2020-01-01"],
       "2020_PRE_DEC":[d for d in earlier if d>="2020-01-01"],
       "COVID_CRASH":[d for d in earlier if "2020-01-01"<=d<="2020-03-23"],
       "COVID_RECOVERY":[d for d in earlier if "2020-03-24"<=d]}
    # Short windows start flat; continuous path calendar results also exported.
    out=Path.home()/"Trinity/research"/("early-validation-"+datetime.now().strftime("%Y%m%d-%H%M%S"));out.mkdir(parents=True,exist_ok=False)
    table=[];curves=[];years=[];parity=[]
    for cost in COSTS:
        for name in WEIGHTS:
            run=f.make_replay(tm,cost,.06,1.,"FIXED",features,modified=False)
            for label,days in windows.items():
                if len(days)<2:continue
                rows,why=run(ordered[name],days)
                row=dict(name=name,costPct=100*cost,window=label,start=days[0],end=days[-1],sessions=len(days),completedSessions=len(rows),status="PASS" if not why and len(rows)==len(days) else "INCOMPLETE",reason=why)
                if row["status"]=="PASS":
                    row.update(calc(rows))
                    years.extend(dict(name=name,costPct=100*cost,window=label,year=y,returnPct=v) for y,v in annual(rows).items())
                    curves.extend(dict(name=name,costPct=100*cost,window=label,date=d,equity=v*f.CAPITAL/100,cash=c*f.CAPITAL/100) for d,v,_,c in rows)
                if label=="ORIGINAL_CONTROL" and name in ("RS40","RS45","RS50") and cost==.005:
                    e=ref[(ref.name==name+"_100_FIXED")&(ref.costPct==.5)&(ref.cashYieldPct==6)].sort_values("date")
                    exact=row["status"]=="PASS" and e.date.tolist()==[r[0] for r in rows] and np.allclose(e.equity,np.array([r[1] for r in rows])*f.CAPITAL/100,rtol=1e-10,atol=1e-7)
                    parity.append(dict(name=name,exactDailyEquity=bool(exact),priorRows=len(e),currentRows=len(rows)))
                table.append(row)
                if row["status"]!="PASS":print("INCOMPLETE",name,label,cost,why,flush=True)
    t=pd.DataFrame(table);y=pd.DataFrame(years);eq=pd.DataFrame(curves)
    t.to_csv(out/"comparison.csv",index=False);y.to_csv(out/"annual.csv",index=False);eq.to_csv(out/"equity.csv",index=False)
    manifest.update(weights={n:list(w) for n,w in WEIGHTS.items()},macroCoverage=coverage,priorParity=parity,windows={n:[d[0],d[-1]] for n,d in windows.items() if d},runnerSHA256=f.sha(Path(__file__).resolve()))
    manifest["limitations"]+=["Earlier validation uses current eligible universe and sector mapping; survivorship and historical eligibility bias remain.","Earlier period did not participate in reported ranking weight research, but this is not a prospective trial.","Original control replay uses refreshed data. Prior daily equity mismatches are disclosed, not silently accepted as identical.","COVID subperiod windows begin flat; full-period and earlier-period curves preserve portfolio state within their own continuous paths.","No missing held/fill marks bridged; incomplete scenarios excluded from metrics."]
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2))
    print("\nORIGINAL CONTROL PARITY\n"+pd.DataFrame(parity).to_string(index=False),flush=True)
    for label in windows:
        q=t[t.window==label]
        cols=["name","costPct","start","end","status"]+[k for k in ("totalReturn","cagr","maxDD","calmar") if k in q]
        print("\n"+label+"\n"+q[cols].round(2).to_string(index=False),flush=True)
    if not y.empty:
        q=y[(y.costPct==.5)&(y.window.isin(["EARLY_INDEPENDENT","FULL_CONTINUOUS","ORIGINAL_CONTROL"]))]
        print("\nCONTINUOUS ANNUAL RETURNS, 0.5% COSTS\n"+q.pivot(index=["window","year"],columns="name",values="returnPct").round(2).to_string(),flush=True)
    print("Research output:",out,flush=True);print("Production unchanged.",flush=True)
if __name__=="__main__":main()
