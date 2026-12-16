"""Frozen V4 extended history and separate execution delays; research-only."""
import argparse, inspect, json, os, sys
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
import trinity_drawdown_frontier as f
import trinity_v4_protect as v4
import trinity_v4_validation as val

def delay_engine():
    src=inspect.getsource(val.replay)
    changes=[
      ("lag=1):","lag=1,exit_lag=None):"),
      ("    ladder,rules,step=focused.CASES[name]","    exit_lag=lag if exit_lag is None else exit_lag\n    ladder,rules,step=focused.CASES[name]"),
      ("exits[s]=(i+lag,d)","exits[s]=(i+exit_lag,d)")
    ]
    for a,b in changes:
        f.require(src.count(a)==1,"Replay anchor changed: "+a);src=src.replace(a,b,1)
    scope=dict(vars(val));exec(compile(src,"<separate execution lag>","exec"),scope)
    return scope["replay"]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"))
    p.add_argument("--prior",default=str(Path.home()/"Trinity/research/v4-focused-20261216-132500"))
    args=p.parse_args()
    app=Path(args.app).resolve();prior=Path(args.prior).resolve()
    os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    f.require((tm.COST,tm.CASH,tm.TRIGGER)==(.005,.06,.075),"Production parameters changed")
    cache=app/"prices_hlc.pkl";c=pd.read_pickle(cache)["close"]
    dates=c.index.sort_values();print("Cache coverage:",dates[0],dates[-1],len(dates),len(c.columns),flush=True)
    # The scanner needs 400 calendar days AND 252 trading sessions.
    # prior_r1 excludes the first potentially partial calendar year.
    # Start only once a complete preceding calendar year is available.
    earliest=max(dates[0]+pd.Timedelta(days=400),dates[252],pd.Timestamp(year=dates[0].year+2,month=1,day=1))
    start=dates[dates>=earliest][0]
    f.require(start<pd.Timestamp("2020-12-07"),"Insufficient older history")
    print("Earliest conservative replay start:",start.date(),flush=True)
    del c
    oldstart=f.START;f.START=str(start.date())
    records,days,manifest,features=f.history(app,cache)
    data=v4.inputs(app,records,days,features)
    f.require(all(f.sha(k)==v for k,v in manifest["inputSHA256"].items()),"Input changed during read")
    rr=val.ranks(records,features)
    original=[d for d in days if d>=oldstart]
    run=delay_engine()
    # Extension changes breadth warmup at the old start. Reproduce prior
    # study with exactly its original undefined first 5/10/20 changes.
    control_data=dict(data);control_data["changes"]={n:a.copy() for n,a in data["changes"].items()}
    i=data["didx"][original[0]]
    for n,a in control_data["changes"].items():a[i:i+n]=np.nan
    for name in val.NAMES:
        rows,t,a,why=run(tm,rr,original,control_data,name,.005,.06,1,1)
        order="native" if name=="RS50_CONTROL" else "daily_batch"
        saved=pd.read_csv(prior/f"equity_{name}_{order}.csv",dtype={"date":str})
        f.require(not why and saved.date.tolist()==original and np.allclose(saved.equity,[x[1] for x in rows],rtol=1e-12,atol=1e-10),"Saved parity failed "+name)
        print("PASS: original daily equity",name,flush=True)
    out=Path.home()/"Trinity/research"/("v4-extended-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True,exist_ok=False)
    windows={"EXTENDED":days,"PRE_2020_DEC":[d for d in days if d<oldstart],
        "COVID_2020":[d for d in days if "2020-01-01"<=d<oldstart],"ORIGINAL":original}
    results=[]
    for name in val.NAMES:
        for window,period in windows.items():
            if len(period)<50:continue
            dd=control_data if window=="ORIGINAL" else data
            for cost,cy in ((.005,.06),(.005,0.),(.01,0.),(.01,.06)):
                pairs=((1,1),(2,1),(1,2),(3,1),(1,3),(2,2),(3,3)) if window in ("EXTENDED","ORIGINAL") else ((1,1),)
                for buy,sell in pairs:
                    rows,t,a,why=run(tm,rr,period,dd,name,cost,cy,buy,sell)
                    valid=not why and len(rows)==len(period)
                    row=dict(name=name,window=window,buyLag=buy,sellLag=sell,costPct=cost*100,cashYieldPct=cy*100,valid=valid,reason=why)
                    if valid:
                        row.update(v4.summary(rows))
                        if buy==sell==1 and cost==.005 and cy==.06:
                            pd.DataFrame(rows,columns=["date","equity","holdings","cash"]).to_csv(out/f"equity_{name}_{window}.csv",index=False)
                    results.append(row)
        pd.DataFrame(results).to_csv(out/"comparison.csv",index=False)
        print("Completed",name,flush=True)
    df=pd.DataFrame(results)
    cols=["name","window","buyLag","sellLag","cagrPct","maxDDPct","calmar"]
    standard=df[df.valid&(df.costPct==.5)&(df.cashYieldPct==6)]
    print("\nEXTENDED / EARLY PERIODS\n"+standard[(standard.buyLag==1)&(standard.sellLag==1)][cols].round(2).to_string(index=False),flush=True)
    print("\nSEPARATE ENTRY / EXIT DELAYS\n"+standard[standard.window=="ORIGINAL"][cols].round(2).to_string(index=False),flush=True)
    print("\nINVALID RUNS\n"+df[~df.valid][["name","window","buyLag","sellLag","reason"]].to_string(index=False),flush=True)
    manifest.update(runnerSHA256=f.sha(__file__),notes=["Fixed present-day eligibility and sectors; this is not point-in-time validation.","Earlier period starts with empty cash portfolio.","Historical macro coverage and first complete yearly pivot constrain history.","Both legs delayed by separate specified trading-session counts."])
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2))
    print("Results:",out,flush=True)
    print("Production unchanged.",flush=True)

if __name__=="__main__":main()
