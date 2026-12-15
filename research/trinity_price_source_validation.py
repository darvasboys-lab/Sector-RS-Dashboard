"""Isolated source-sensitivity replays; never modifies production or adjudicates disputed prices."""
import argparse, gc, json, os, sys, subprocess
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
import trinity_drawdown_frontier as f
import trinity_ema_respect_study as e

START="2018-02-06"; CUT="2020-12-07"; END="2026-10-26"
WEIGHTS={"RS40":np.array([.4,.25,.2,.15]),"RS45":np.array([.45,.25*11/12,.2*11/12,.15*11/12]),"RS50":np.array([.5,.25*5/6,.2*5/6,.15*5/6]),"RS55":np.array([.55,.1875,.15,.1125]),"RS40_EMA40":np.array([.4,.125,.4,.075])}
def require(x,msg):f.require(x,msg)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"))
    p.add_argument("--data",default=str(Path.home()/"Trinity/research/historical-data"))
    a=p.parse_args();app=Path(a.app).resolve();data=Path(a.data).resolve()
    os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    root=data/"nse-eod";rev=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    require(rev=="fcb37141b8296f3b4b6dcac129064884ecb4ae1d","Unexpected archive revision")
    require(not subprocess.check_output(["git","-C",str(root),"status","--porcelain","--untracked-files=no"],text=True).strip(),"Archive tracked files modified")
    oldpath=app/"prices_hlc.pkl";oldhash=f.sha(oldpath)
    raw=pd.read_pickle(oldpath)
    keys=("close","high","low");old={k:raw[k].sort_index().loc[:END].copy() for k in keys};del raw
    dates=old["close"].index;names=old["close"].columns
    require(dates.is_unique and names.is_unique and pd.Timestamp(END) in dates,"Unexpected old cache dates")
    files={}
    for x in (root/"data/store").rglob("*.parquet"):
        key=x.stem.upper()
        require(key not in files,"Duplicate archive key "+key);files[key]=x
    common_names=sorted(set(names)&set(files));require("AHLUCONT" in common_names,"Missing AHLUCONT")
    alt={k:pd.DataFrame(np.nan,index=dates,columns=common_names) for k in keys}
    report=[];calendar=set()
    for sym in common_names:
        d=pd.read_parquet(files[sym],columns=["date","close","high","low","adj_factor"]).set_index("date").sort_index()
        require(d.index.is_unique,"Duplicate dates "+sym)
        a=d.adj_factor;require((np.isfinite(a)&(a>0)).all(),"Bad adjustment "+sym)
        d=d[list(keys)].div(a,axis=0)
        good=np.isfinite(d).all(axis=1)&(d.low>0)&(d.low<=d.close)&(d.close<=d.high)
        d=d.where(good);calendar.update(d.index[good])
        for k in keys:alt[k][sym]=d[k].reindex(dates)
        oc=old["close"][sym];nc=alt["close"][sym]
        r=pd.concat([oc.rename("old"),nc.rename("archive")],axis=1).where(lambda q:np.isfinite(q)&(q>0)).pct_change(fill_method=None).dropna()
        report.append(dict(symbol=sym,oldBars=int(oc.notna().sum()),archiveBars=int(nc.notna().sum()),commonReturns=len(r),oldOnly=int((oc.notna()&nc.isna()).sum()),archiveOnly=int((oc.isna()&nc.notna()).sum()),maxReturnDiffPP=100*(r.old-r.archive).abs().max()))
    require(f.sha(oldpath)==oldhash,"Production cache changed during read")
    # Use identical market calendar for all tests. No individual missing mark filled.
    days=dates[dates.isin(calendar)]
    missing=dates.difference(days)
    require(pd.Timestamp(START) in days and pd.Timestamp(END) in days,"Missing exact comparison endpoints")
    print("Matching filenames:",len(common_names),"of",len(names),"| common calendar:",len(days),"| excluded dates:",[str(x.date()) for x in missing],flush=True)
    out=data/("price-source-validation-"+datetime.now().strftime("%Y%m%d-%H%M%S"));out.mkdir(exist_ok=False)
    pd.DataFrame(report).to_csv(out/"coverage.csv",index=False)
    inspect=pd.concat([old["close"]["AHLUCONT"].rename("old"),alt["close"]["AHLUCONT"].rename("archive")],axis=1).loc["2020-03-01":"2020-11-30"]
    inspect.to_csv(out/"ahlucont_2020.csv")
    print("\nAHLUCONT 2020 audit:",flush=True)
    for k in inspect:
        x=inspect[k].dropna()
        print(k,"valid bars",len(x),"distinct closes",x.nunique(),"first",x.iloc[0],"last",x.iloc[-1],flush=True)
    f.START=START;f.END=END
    full=[];curves=[];trades=[];annual=[];manifests={};reference={}
    for label,replace in (("OLD_CONTROL",[]),("AHLUCONT_ONLY",["AHLUCONT"]),("ARCHIVE_MATCHED",common_names)):
        cache={k:old[k].loc[days].copy() for k in keys}
        for k in keys:
            if replace:cache[k].loc[:,replace]=alt[k].loc[days,replace]
        cp=out/(label+".pkl")
        pd.to_pickle(cache,cp);del cache;gc.collect()
        try:
            records,sessions,manifest,features=f.history(app,cp)
            manifests[label]=manifest
            windows={"FULL":sessions,"EARLY":[d for d in sessions if d<CUT],"LATE":[d for d in sessions if d>=CUT]}
            # All variants share scanner tiers and native replay.
            for name,w in WEIGHTS.items():
                if name=="RS55":
                    ordered={d:{"marks":records[d]["marks"],"ranked":f.reorder(records[d]["ranked"],features[d]["rank"],("rs",.55))} for d in sessions}
                elif name=="RS45":
                    ordered={d:{"marks":records[d]["marks"],"ranked":f.reorder(records[d]["ranked"],features[d]["rank"],("rs",.45))} for d in sessions}
                else:ordered=e.ranked_for(name,w,records,sessions,features)
                for cost in (.005,.01):
                    for win,dates1 in windows.items():
                        run,tr=e.instrument(tm,cost)
                        rows,why=run(ordered,dates1)
                        ok=not why and len(rows)==len(dates1)
                        base=dict(source=label,name=name,window=win,costPct=100*cost,status="PASS" if ok else "INCOMPLETE",reason=why,sessions=len(dates1),completed=len(rows))
                        if ok:
                            native=f.make_replay(tm,cost,.06,1.,"FIXED",features,modified=False)
                            require(rows==e.checked(native,ordered,dates1),"Instrumentation parity failed")
                            base.update(e.metrics(rows))
                            if tr:base.update(e.trade_stats(tr))
                            annual.extend(dict(source=label,name=name,window=win,costPct=100*cost,year=y,returnPct=v) for y,v in e.annual(rows).items())
                            if win=="FULL":
                                curves.extend(dict(source=label,name=name,costPct=100*cost,date=d,equity=v*f.CAPITAL/100,cash=c*f.CAPITAL/100) for d,v,_,c in rows)
                                trades.extend(dict(source=label,name=name,costPct=100*cost,**t) for t in tr)
                        else:print("INCOMPLETE",label,name,win,cost,why,flush=True)
                        full.append(base)
                del ordered
            del records,features;gc.collect()
        finally:
            # Generated scratch cache only; preserve input fingerprints in manifest.
            cp.unlink(missing_ok=True)
        pd.DataFrame(full).to_csv(out/"comparison.csv",index=False)
        print("Completed",label,flush=True)
    t=pd.DataFrame(full);y=pd.DataFrame(annual)
    pd.DataFrame(curves).to_csv(out/"equity.csv",index=False);pd.DataFrame(trades).to_csv(out/"trades.csv",index=False);y.to_csv(out/"annual.csv",index=False)
    print("\nSAME-CALENDAR PRICE SOURCE COMPARISON",flush=True)
    print(t[["source","name","window","costPct","status","cagr","dd","calmar"]].round(2).to_string(index=False),flush=True)
    if not y.empty:
        print("\nANNUAL RETURNS | FULL | 0.5% COST",flush=True)
        q=y[(y.window=="FULL")&(y.costPct==.5)]
        print(q.pivot(index=["source","name"],columns="year",values="returnPct").round(2).to_string(),flush=True)
    (out/"inputs.json").write_text(json.dumps(dict(archiveRevision=rev,oldCacheSHA256=oldhash,excludedCalendarDates=[str(x.date()) for x in missing],matchedSymbols=len(common_names),unmatchedSymbols=sorted(set(names)-set(common_names)),manifests=manifests,limitations=["Alternative prices raw HLC divided by supplied adjustment factor; no independent action adjudication.","Matching filename is a candidate identity, not verified ISIN history.","Archive matched columns replaced wholesale on common market calendar; unmatched columns retain old cache; this is a hybrid source sensitivity test, not a fully independent or PIT backtest.","Missing per-symbol marks never backfilled; incomplete replays have no performance metrics.","Comparison ends October 26, 2026, not December 11; same-calendar old control is the reference.","Current sector and eligibility biases remain."]),indent=2))
    print("\nResearch output:",out,flush=True);print("Production unchanged.",flush=True)
if __name__=="__main__":main()
