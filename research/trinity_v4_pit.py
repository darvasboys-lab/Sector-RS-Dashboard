"""Research-only PIT Nifty 500 proxy; frozen RS50/V4 rules, archived NSE prices.
Monthly disclosure universe and industry labels. Neutral macro for taxonomy parity.
No live writes, no silent price fills or delisting assumptions."""
import argparse, json, os, sys, gc
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
import trinity_drawdown_frontier as f
import trinity_v4_protect as v4
import trinity_v4_validation as val

START="2017-01-02"; END="2026-10-26"
WARM="2015-01-01"
FIELDS=("open","high","low","close")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"))
    p.add_argument("--audit",default=str(Path.home()/"Trinity/research/pit-readiness-20261216-141331"))
    p.add_argument("--start",default=START)
    args=p.parse_args()
    app=Path(args.app).resolve();audit=Path(args.audit).resolve()
    f.require(args.start>=START and args.start<END,"Invalid start")
    root=Path.home()/"Trinity/research/historical-data"
    store=root/"nse-eod/data/store"
    membership=root/"nifty-pit/output/pit_nifty_500.parquet"
    os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    from sector_catchup import build
    from top_one_ema20_research import dashboard_rank
    from strategy_g_panel import explain_ranked
    f.require((tm.COST,tm.CASH,tm.TRIGGER)==(.005,.06,.075),"Production rules changed")
    out=Path.home()/"Trinity/research"/("v4-pit-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True,exist_ok=False)
    inputs=[membership,audit/"identity_matches.csv",audit/"daily_price_coverage.csv",
            app/"sector_catchup.py",app/"top_one_ema20_research.py",app/"strategy_g_panel.py",
            app/"recommendation_journal.py",app/"trinity_v2_feed.py",app/"clean_runner.py",app/"rotation_patterns.py"]
    fingerprints={str(x):f.sha(x) for x in inputs}
    m=pd.read_parquet(membership,columns=["as_of_date","pit_available_date","isin","industry"])
    m["available"]=pd.to_datetime(m.pit_available_date).dt.normalize()
    m["asof"]=pd.to_datetime(m.as_of_date).dt.normalize()
    m["isin"]=m["isin"].astype("string").str.strip().str.upper()
    m=m[m.available.between("2016-01-01",END)&m["isin"].str.fullmatch(r"IN[A-Z0-9]{10}",na=False)].copy()
    f.require(not m.empty and (m.available>=m.asof).all(),"Invalid publication dates")
    im=pd.read_csv(audit/"identity_matches.csv",parse_dates=["available","barDate"],dtype={"isin":str,"file":str})
    im=im[(im.barDate<im.available)&((im.available-im.barDate).dt.days<=10)]
    im=im.drop_duplicates(["available","isin","file"])
    im=im[im.groupby(["available","isin"]).file.transform("size")==1]
    m=m.merge(im[["available","isin","file","barDate"]],on=["available","isin"],how="left")
    allsnaps={};coverage=[]
    for d,g in m.groupby("available"):
        g=g[g.asof==g.asof.max()].copy()
        n=g["isin"].nunique()
        g=g[g.file.notna()&g.industry.notna()&g.industry.astype(str).str.strip().ne("")]
        # Conflicting industry or multiple identities for one archive file: omit, disclose.
        g=g.drop_duplicates(["isin","file","industry"])
        g=g[(g.groupby("isin").file.transform("size")==1)&(g.groupby("file")["isin"].transform("size")==1)]
        allsnaps[d]=g
        coverage.append(dict(available=d,members=n,mapped=len(g),pct=100*len(g)/n if n else 0.))
    coverage=pd.DataFrame(coverage);coverage.to_csv(out/"snapshot_coverage.csv",index=False)
    cal=pd.read_csv(audit/"daily_price_coverage.csv",parse_dates=["date"])
    # Broad exchange activity proxy: exclude sparse archive-only dates.
    # This is not claimed to be an independently certified exchange calendar.
    cal=cal[cal.date.between(WARM,END)].sort_values("date")
    cal.to_csv(out/"calendar_audit.csv",index=False)
    dates=pd.DatetimeIndex(cal.loc[cal.validEQFiles>=100,"date"])
    f.require(dates.is_unique and len(dates)>1000,"Calendar coverage invalid")
    days=[str(d.date()) for d in dates if str(d.date())>=args.start]
    snapdates=pd.DatetimeIndex(sorted(allsnaps))
    # Strictly prior disclosure date; no assumed intraday publication timestamp.
    si=snapdates.searchsorted(pd.to_datetime(days),side="left")-1
    f.require((si>=0).all(),"No earlier disclosure")
    periods={}
    for d,i in zip(days,si):periods.setdefault(snapdates[i],[]).append(d)
    f.require(all((pd.Timestamp(ds[-1])-snap).days<=50 for snap,ds in periods.items()),"Stale disclosure")
    selected=coverage[coverage.available.isin(periods)]
    print("PIT sessions:",len(days),"snapshots:",len(periods),"minimum mapped coverage:",round(selected.pct.min(),2),flush=True)
    # Use archive file identity as a stable identifier across symbol/ISIN changes.
    # The input audit matches only prior dated ISIN observations.
    files=sorted(set().union(*(set(allsnaps[s].file) for s in periods)))
    identity={}
    for snap in periods:
        for r in allsnaps[snap].itertuples():
            identity.setdefault(r.file,[]).append((snap,r.barDate,r.isin))
    series={k:{} for k in FIELDS};flags=[];factor_changes=[];archive_hashes={}
    for j,file in enumerate(files,1):
        path=(store/file).resolve()
        f.require(path.is_relative_to(store.resolve()),"Unsafe archive file")
        archive_hashes[file]=f.sha(path)
        q=pd.read_parquet(path,columns=["date","symbol","series","isin","adj_factor",*FIELDS])
        q["date"]=pd.to_datetime(q.date).dt.normalize()
        q=q[q.series.astype(str).str.upper().eq("EQ")].sort_values("date")
        f.require(not q.date.duplicated().any(),"Duplicate EQ price date "+file)
        q=q.set_index("date")
        for snap,bar,isin in identity[file]:
            f.require(bar<snap and bar in q.index and str(q.at[bar,"isin"]).strip().upper()==isin,"Identity audit no longer matches "+file)
        q=q.loc[WARM:END]
        factor=q.adj_factor.astype(float)
        valid=np.isfinite(factor)&(factor>0)
        for k in FIELDS:valid&=np.isfinite(q[k])&(q[k]>0)
        valid&=(q.high>=q[["open","close"]].max(axis=1))&(q.low<=q[["open","close"]].min(axis=1))
        adj=q[list(FIELDS)].div(factor,axis=0).where(valid,axis=0).reindex(dates)
        ret=adj.close.pct_change(fill_method=None)
        for d,v in ret[ret.abs()>.30].items():
            flags.append(dict(file=file,date=str(d.date()),returnPct=100*v))
        fc=factor.pct_change(fill_method=None)
        for d,v in fc[fc.abs()>1e-8].items():
            factor_changes.append(dict(file=file,date=str(d.date()),factorChangePct=100*v,adjustedReturnPct=100*ret.get(d,np.nan)))
        for k in FIELDS:series[k][file]=adj[k]
        f.require(f.sha(path)==archive_hashes[file],"Archive changed while reading "+file)
        if j%200==0:print("Loaded",j,"/",len(files),"historical identities",flush=True)
    cache={k:pd.DataFrame(v,index=dates) for k,v in series.items()}
    del series;gc.collect()
    flags=pd.DataFrame(flags,columns=["file","date","returnPct"])
    flags.to_csv(out/"extreme_adjusted_returns.csv",index=False)
    pd.DataFrame(factor_changes,columns=["file","date","factorChangePct","adjustedReturnPct"]).to_csv(out/"factor_changes.csv",index=False)
    # Fixed monthly universe within each disclosure interval. Rebuild scanner
    # with full available warmup and stop at last signal of interval. Historical
    # peer metrics use the constituents known at that signal, not today's list.
    # Only emit signals in the active interval, never earlier historical rows.
    c=cache["close"];e20=c.ewm(span=20,adjust=False,min_periods=20).mean()
    e30=c.ewm(span=30,adjust=False,min_periods=30).mean()
    records={};bvalues={};macro={}
    coverage_daily=[]
    for k,(snap,ds) in enumerate(periods.items(),1):
        g=allsnaps[snap]
        mapping=dict(zip(g.file,g.industry.astype(str).str.strip()))
        members=sorted(mapping)
        f.require(len(members)>=300,"Insufficient mapped membership "+str(snap))
        sub={key:frame.loc[:ds[-1],members] for key,frame in cache.items()}
        radar=build(sub,mapping,set(members),str(snap.date()),snapshot_limit=len(ds))
        for d in ds:
            f.require(d in radar["dates"],"Missing scanner date "+d)
            rows=dashboard_rank(radar["dates"][d]["rows"],macro,set(members))
            ranked=tm.ranked([explain_ranked(r,macro,i) for i,r in enumerate(rows,1)])
            choices=[{"symbol":r["symbol"],"sector":r["sector"]} for r in ranked]
            details={r["symbol"]:r for r in ranked}
            ordered=f.reorder(choices,details,("rs",.5))
            records[d]={"ranked":ordered}
            bar=c.loc[d,members];ema=e20.loc[d,members]
            valid=bar.notna()
            bvalues[d]=float(100*((bar>ema)&valid).sum()/valid.sum()) if valid.any() else np.nan
            coverage_daily.append(dict(date=d,disclosure=str(snap.date()),members=len(members),validPrices=int(valid.sum()),candidates=len(ordered)))
        del radar,sub;gc.collect()
        print("Scanner interval",k,"/",len(periods),str(snap.date()),ds[0],ds[-1],flush=True)
    pd.DataFrame(coverage_daily).to_csv(out/"daily_membership.csv",index=False)
    # Marks include former constituents, so removal from the index is not
    # an artificial exit. Missing actual held or fill bars invalidate replay.
    candidates=sorted({x["symbol"] for r in records.values() for x in r["ranked"]})
    f.require(bool(candidates),"No ranked stocks")
    cols=c[candidates].loc[days];a=e20[candidates].loc[days];b=e30[candidates].loc[days]
    for i,d in enumerate(days):
        x,y,z=cols.iloc[i].to_numpy(),a.iloc[i].to_numpy(),b.iloc[i].to_numpy()
        good=np.isfinite(x)&np.isfinite(y)&np.isfinite(z)&(x>0)&(y>0)&(z>0)
        marks={candidates[j]:[float(x[j]),float(y[j]),float(z[j])] for j in np.flatnonzero(good)}
        records[d]["marks"]=marks
        records[d]["ranked"]=[r for r in records[d]["ranked"] if r["symbol"] in marks]
    breadth=np.array([bvalues[d] for d in days])
    data=dict(didx={d:i for i,d in enumerate(days)},idx={s:i for i,s in enumerate(candidates)},
        ratio=np.full(len(days),np.nan),changes={n:np.r_[np.full(n,np.nan),breadth[n:]-breadth[:-n]] for n in (5,10,20)})
    f.require(all(f.sha(path)==h for path,h in fingerprints.items()),"Input changed")
    f.require(all(f.sha(store/file)==h for file,h in archive_hashes.items()),"Archive changed")
    manifest=dict(period=[days[0],days[-1]],sessions=len(days),candidateSymbols=len(candidates),
        inputSHA256=fingerprints,archiveSHA256=archive_hashes,runnerSHA256=f.sha(__file__),
        limitations=["Monthly Nifty 500 disclosure proxy; not original daily NSE eligibility.",
            "RS universe is then-known mapped constituents, not entire NSE. Historical industry labels replace production sectors.",
            "Macro contribution neutral for every strategy; historical taxonomy does not match production macro sector labels.",
            "Archive OHLC divided by supplied adj_factor. Not independently certified for every corporate action; extreme moves and factor changes logged.",
            "Calendar uses at least 100 valid EQ archive files; sparse dates excluded and reported.",
            "No future membership used; strict next-session availability convention. Missing marks invalidate rather than silently bridge.",
            "Missing historical identities are omitted, not silently replaced. Monthly industry peers are reconstructed as known at each signal.",
            "Sector label is latched at entry as in native replay; subsequent reclassifications do not force exits.",
            "This is a frozen-rule robustness test on a different universe and source, not a reproduction of production CAGR."])
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2))
    results=[]
    windows={"FULL":days,"EARLY":[d for d in days if d<"2020-12-07"],"LATER":[d for d in days if d>="2020-12-07"]}
    for name in val.NAMES:
        for window,period in windows.items():
            if len(period)<50:continue
            for cost,cy in ((.005,.06),(.005,0.),(.01,0.)):
                # Fresh-window breadth deltas must not use earlier dates,
                # matching prior frozen-window convention.
                dd=dict(data);dd["changes"]={n:x.copy() for n,x in data["changes"].items()}
                idx=data["didx"][period[0]]
                for n,x in dd["changes"].items():x[idx:idx+n]=np.nan
                result,rows,trades,attr=val.evaluate(tm,records,period,dd,name,cost,cy,1)
                row=dict(name=name,window=window,costPct=cost*100,cashYieldPct=cy*100,**result)
                row["completedSessions"]=len(rows);row["expectedSessions"]=len(period)
                results.append(row)
                suffix=f"{name}_{window}_{cost}_{cy}"
                pd.DataFrame(rows,columns=["date","equity","holdings","cash"]).to_csv(out/f"equity_{suffix}.csv",index=False)
                trades=pd.DataFrame(trades)
                trades.to_csv(out/f"trades_{suffix}.csv",index=False)
                if not trades.empty and not flags.empty:
                    q=trades.merge(flags,left_on="symbol",right_on="file")
                    q=q[(q.date>=q.entryDate)&(q.date<=q.exitDate)]
                    q.to_csv(out/f"extreme_held_{suffix}.csv",index=False)
                if result["valid"]:
                    print(name,window,cost,cy,round(result["cagrPct"],2),round(result["maxDDPct"],2),flush=True)
                else:print("INVALID",name,window,cost,cy,result.get("reason"),flush=True)
        pd.DataFrame(results).to_csv(out/"comparison.csv",index=False)
    df=pd.DataFrame(results)
    cols=["name","window","costPct","cashYieldPct","valid","cagrPct","maxDDPct","calmar","reason","completedSessions","expectedSessions"]
    print("\nPIT FROZEN RULE COMPARISON\n"+df.reindex(columns=cols).round(2).to_string(index=False),flush=True)
    print("Extreme adjusted returns (>30% absolute):",len(flags),"factor changes:",len(factor_changes),flush=True)
    print("Results:",out,flush=True)
    print("Production unchanged. No strategy promoted.",flush=True)
if __name__=="__main__":main()
