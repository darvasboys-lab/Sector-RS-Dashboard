"""Read-only drawdown/recovery study of saved continuous equity; benchmark never forward-filled."""
import argparse, hashlib, json
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd

THRESHOLDS=(5,10,15,20,25,30)
MONTHS=(1,3,6,12)
NAMES=("RS40","RS45","RS50","RS40_EMA40")
CAPITAL=3000000.
def require(v,msg):
    if not v:raise RuntimeError(msg)
def sha(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return h.hexdigest()
def clean(s):
    s=s.copy();s.index=pd.DatetimeIndex(pd.to_datetime(s.index)).tz_localize(None).normalize()
    require(s.index.is_unique,"Duplicate index dates")
    s=pd.to_numeric(s,errors="coerce").sort_index()
    return s.where(np.isfinite(s)&(s>0))
def pct(a,b):return 100*(a/b-1)
def episodes(s,initial=None):
    # Peak starts at initial capital, or first observed close in a matched segment.
    a=s.to_numpy();dates=s.index
    peak=float(a[0] if initial is None else initial);pi=0;active=None;out=[]
    for i,v in enumerate(a):
        if v>=peak:
            if active is not None:
                active["recovery"]=i;out.append(active);active=None
            peak=float(v);pi=i
        else:
            if active is None:active=dict(peak=pi,peakValue=peak,trough=i,recovery=None)
            elif v<a[active["trough"]]:active["trough"]=i
    if active is not None:out.append(active)
    return out
def forward(s,i,m):
    j=s.index.searchsorted(s.index[i]+pd.DateOffset(months=m))
    return pct(s.iloc[j],s.iloc[i]) if j<len(s) else np.nan
def episode_tables(s,name,scope,initial=None,benchmark=None,companions=None):
    events=[];crossings=[];a=s.to_numpy();d=s.index
    for eid,e in enumerate(episodes(s,initial),1):
        p,t,r=e["peak"],e["trough"],e["recovery"];end=len(s)-1 if r is None else r
        pv=e["peakValue"];depth=pct(a[t],pv)
        base=dict(scope=scope,name=name,episode=eid,peakDate=d[p],troughDate=d[t],recoveryDate=d[r] if r is not None else pd.NaT,
          recovered=r is not None,maxDD=depth,underwaterDays=(d[end]-d[p]).days,underwaterSessions=end-p,
          peakToTroughDays=(d[t]-d[p]).days,troughToRecoveryDays=(d[r]-d[t]).days if r is not None else np.nan)
        events.append(base)
        for threshold in THRESHOLDS:
            hits=np.flatnonzero(a[p:end+1]/pv-1<=-threshold/100+1e-12)
            if not len(hits):continue
            i=p+int(hits[0])
            x=dict(base,threshold=threshold,hitDate=d[i],hitDD=pct(a[i],pv),daysFromHit=(d[end]-d[i]).days,
                   sessionsFromHit=end-i,furtherDownside=pct(a[i:end+1].min(),a[i]))
            for m in MONTHS:x[f"forward{m}M"]=forward(s,i,m)
            if benchmark is not None:
                b=benchmark.to_numpy()
                x["benchmarkSincePeak"]=pct(b[i],b[p])
                x["benchmarkOwnDD"]=pct(b[i],b[:i+1].max())
                x["relativePP"]=x["hitDD"]-x["benchmarkSincePeak"]
                # Same-interval benchmark return, not a comparison of unrelated peak dates.
                x["context"]="BOTH_DOWN" if x["benchmarkSincePeak"]<=-threshold else "BENCHMARK_LESS_DOWN" if x["benchmarkSincePeak"]<0 else "BENCHMARK_FLAT_OR_UP"
                for m in MONTHS:x[f"benchmarkForward{m}M"]=forward(benchmark,i,m)
                if r is not None:x["benchmarkAtStrategyRecovery"]=pct(b[r],b[p])
            for k,other in (companions or {}).items():
                x[k+"_sincePeak"]=pct(other.iloc[i],other.iloc[p])
                x[k+"_ownDD"]=pct(other.iloc[i],other.iloc[:i+1].max())
                for m in MONTHS:x[k+f"_forward{m}M"]=forward(other,i,m)
            crossings.append(x)
    return events,crossings
def summarize(df,keys):
    if df.empty:return pd.DataFrame()
    result=[]
    for key,g in df.groupby(keys,dropna=False):
        if not isinstance(key,tuple):key=(key,)
        recovered=g[g.recovered]
        row=dict(zip(keys,key));row.update(episodes=len(g),recovered=len(recovered),unrecovered=len(g)-len(recovered),
            medianRecoveryDays=recovered.daysFromHit.median(),worstCompletedRecoveryDays=recovered.daysFromHit.max(),
            longestUnrecoveredDays=g.loc[~g.recovered,"daysFromHit"].max(),
            worstFurtherDownside=g.furtherDownside.min(),worstEpisodeDD=g.maxDD.min())
        for m in MONTHS:
            v=g[f"forward{m}M"].dropna();row.update({f"n{m}M":len(v),f"median{m}M":v.median(),f"worst{m}M":v.min(),f"positive{m}M":100*(v>0).mean() if len(v) else np.nan})
        result.append(row)
    return pd.DataFrame(result)
def longest_block(valid):
    runs=[];start=None
    for i,v in enumerate(valid):
        if v and start is None:start=i
        if not v and start is not None:runs.append((start,i));start=None
    if start is not None:runs.append((start,len(valid)))
    return max(runs,key=lambda q:q[1]-q[0]) if runs else (0,0)
def correlation(p):
    rows=[]
    for freq in ("daily","weekly","monthly"):
        # Complete return intervals; omit initial and trailing partial weekly/monthly bins.
        levels=p if freq=="daily" else p.groupby(p.index.to_period("W-FRI" if freq=="weekly" else "M")).last().iloc[1:-1]
        ret=levels.pct_change(fill_method=None).dropna()
        b=ret["MIDSMALL400"]
        for n in NAMES:
            a=ret[n];down=b<0;up=b>0
            rows.append(dict(name=n,frequency=freq,n=len(ret),correlation=a.corr(b),
                downN=int(down.sum()),upN=int(up.sum()),downCapture=100*a[down].mean()/b[down].mean() if down.any() else np.nan,
                upCapture=100*a[up].mean()/b[up].mean() if up.any() else np.nan,
                bothDownPct=100*(a[down]<0).mean() if down.any() else np.nan))
    return pd.DataFrame(rows)
def self_test():
    s=pd.Series([100,95,90,85,100,105,95,96],index=pd.date_range("2020-01-01",periods=8))
    e,c=episode_tables(s,"TEST","TEST")
    require(len(e)==2 and e[0]["recovered"] and not e[1]["recovered"],"Episode self-test")
    x=[r for r in c if r["episode"]==1 and r["threshold"]==10][0]
    require(x["daysFromHit"]==2 and abs(x["furtherDownside"]+5.55555555555556)<1e-8,"Threshold self-test")
    require(longest_block([False,True,True,False,True])==(1,3),"Coverage self-test")
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--equity",default=str(Path.home()/"Trinity/research/early-validation-20261216-014327/equity.csv"))
    p.add_argument("--index",default=str(Path.home()/"Trinity/v2/current/app/market_index_prices.pkl"))
    p.add_argument("--index-csv",help="Optional verified Nifty MidSmallcap 400 price index CSV, columns date,close")
    args=p.parse_args();self_test()
    ep=Path(args.equity);eh=sha(ep);raw=pd.read_csv(ep,parse_dates=["date"])
    q=raw[(raw.window=="FULL_CONTINUOUS")&np.isclose(raw.costPct,.5)&raw.name.isin(NAMES)]
    require(not q.duplicated(["date","name"]).any(),"Duplicate equity rows")
    s=q.pivot(index="date",columns="name",values="equity").sort_index().reindex(columns=NAMES)
    require(len(s)==2184 and str(s.index[0].date())=="2018-02-06" and str(s.index[-1].date())=="2026-12-11","Unexpected extended equity dates")
    require(np.isfinite(s.to_numpy()).all() and (s>0).all().all(),"Incomplete equity")
    for n,target in {"RS40":5696.75,"RS45":10235.51,"RS50":11536.01,"RS40_EMA40":8058.77}.items():
        require(abs(pct(s[n].iloc[-1],CAPITAL)-target)<.011,"Saved equity control mismatch "+n)
    require(sha(ep)==eh,"Equity file changed")
    out=Path.home()/"Trinity/research"/("market-recovery-"+datetime.now().strftime("%Y%m%d-%H%M%S"));out.mkdir(parents=True,exist_ok=False)
    all_e=[];all_c=[]
    for n in NAMES:
        e,c=episode_tables(s[n],n,"FULL_STRATEGY",CAPITAL);all_e+=e;all_c+=c
    full=pd.DataFrame(all_c)
    summ=summarize(full,["name","threshold"])
    summ.to_csv(out/"full_strategy_recovery.csv",index=False)
    print("\nFULL STRATEGY RECOVERY | one first crossing per episode | days from threshold",flush=True)
    cols=["name","threshold","episodes","recovered","unrecovered","medianRecoveryDays","worstCompletedRecoveryDays","longestUnrecoveredDays","worstFurtherDownside","n3M","median3M","n6M","median6M","n12M","median12M"]
    print(summ[cols].round(2).to_string(index=False),flush=True)
    print("\nDEEPEST FULL STRATEGY EPISODES",flush=True)
    ev=pd.DataFrame(all_e)
    print(ev.sort_values(["name","maxDD"]).groupby("name").head(5).round(2).to_string(index=False),flush=True)
    manifest=dict(equity=str(ep),equitySHA256=eh,costPct=.5,benchmark="Nifty MidSmallcap 400 price index",benchmarkStatus="UNAVAILABLE",
       assumptions=["Strategy return includes assumed 6% cash yield and transaction costs; benchmark price index excludes dividends and costs.",
        "One first threshold crossing per peak-to-recovery episode; thresholds are nested and episodes/forward windows are not independent.",
        "Recovery days measured from first threshold hit, not trough. Unrecovered episodes right-censored; median recovery uses completed episodes only.",
        "Forward returns use first trading close on or after calendar-month target; unavailable future horizons excluded and sample counts reported.",
        "Same-date comparison starts at first common close and may miss previous historical peaks; no forward fill, no bridging missing sessions.",
        "These are retrospective descriptive observations, not recovery forecasts. Current eligibility/sector bias remains."])
    try:
        ip=Path(args.index_csv or args.index);ih=sha(ip)
        if args.index_csv:
            z=pd.read_csv(ip);b=clean(z.set_index("date")["close"])
        else:
            z=pd.read_pickle(ip);b=clean(z["midsmall400"]["close"])
        require(sha(ip)==ih,"Index file changed")
        aligned=b.reindex(s.index);valid=aligned.notna().to_numpy();lo,hi=longest_block(valid)
        manifest.update(indexPath=str(ip),indexSHA256=ih,indexFirst=str(b.first_valid_index()),indexLast=str(b.last_valid_index()),matchedSessions=int(valid.sum()),expectedSessions=len(s),missingSessions=int((~valid).sum()))
        pd.DataFrame({"date":s.index[~valid]}).to_csv(out/"missing_benchmark_dates.csv",index=False)
        print("\nBENCHMARK COVERAGE",json.dumps({k:manifest[k] for k in ("indexFirst","indexLast","matchedSessions","expectedSessions","missingSessions")}),flush=True)
        require(hi-lo>=60,"Fewer than 60 consecutive matched sessions; provide verified index CSV")
        common=s.iloc[lo:hi].copy();common["MIDSMALL400"]=aligned.iloc[lo:hi]
        manifest.update(benchmarkStatus="FULL" if hi-lo==len(s) else "PARTIAL_LONGEST_CONTIGUOUS",commonStart=str(common.index[0].date()),commonEnd=str(common.index[-1].date()),commonSessions=len(common))
        print("MATCHED PERIOD",manifest["commonStart"],manifest["commonEnd"],manifest["benchmarkStatus"],flush=True)
        common.to_csv(out/"matched_equity.csv")
        corr=correlation(common);corr.to_csv(out/"correlation_capture.csv",index=False)
        print("\nCORRELATION AND CAPTURE | conditional arithmetic mean return ratios\n"+corr.round(2).to_string(index=False),flush=True)
        # First common close is baseline, not pre-existing all-time high.
        for n in NAMES:
            e,c=episode_tables(common[n],n,"MATCHED",benchmark=common.MIDSMALL400);all_e+=e;all_c+=c
        e,c=episode_tables(common.MIDSMALL400,"MIDSMALL400","MATCHED",companions={n:common[n] for n in NAMES});all_e+=e;all_c+=c
        matched=pd.DataFrame([x for x in all_c if x["scope"]=="MATCHED"])
        if not matched.empty:
            sm=summarize(matched,["name","threshold"]);sm.to_csv(out/"matched_recovery.csv",index=False)
            print("\nMATCHED RECOVERY\n"+sm[cols].round(2).to_string(index=False),flush=True)
            strat=matched[matched.name.isin(NAMES)]
            if not strat.empty:
                ctx=summarize(strat,["name","threshold","context"]);ctx.to_csv(out/"market_context.csv",index=False)
                print("\nMARKET CONTEXT AT STRATEGY FIRST THRESHOLD CROSSING\n"+ctx[["context"]+cols].round(2).to_string(index=False),flush=True)
            idx=matched[matched.name=="MIDSMALL400"]
            rows=[]
            for th,g in idx.groupby("threshold"):
                for n in NAMES:
                    r=dict(threshold=th,name=n,episodes=len(g),medianStrategySinceIndexPeak=g[n+"_sincePeak"].median(),medianStrategyOwnDD=g[n+"_ownDD"].median())
                    for m in MONTHS:
                        v=g[n+f"_forward{m}M"].dropna();bv=g.loc[v.index,f"forward{m}M"]
                        r.update({f"n{m}M":len(v),f"median{m}M":v.median(),f"indexMedian{m}M":bv.median(),f"outperform{m}M":100*(v>bv).mean() if len(v) else np.nan})
                    rows.append(r)
            ib=pd.DataFrame(rows);ib.to_csv(out/"index_triggered_forward.csv",index=False)
            print("\nSTRATEGY RETURNS AFTER INDEX DRAWDOWN THRESHOLDS\n"+ib.round(2).to_string(index=False),flush=True)
        yearly=common.groupby(common.index.year).last().pct_change(fill_method=None)*100
        yearly.iloc[0]=100*(common.groupby(common.index.year).last().iloc[0]/common.iloc[0]-1)
        yearly.to_csv(out/"matched_annual.csv")
        print("\nMATCHED CALENDAR RETURNS (first/last years may be partial)\n"+yearly.round(2).to_string(),flush=True)
    except (OSError,KeyError,ValueError,TypeError,RuntimeError,AttributeError) as exc:
        manifest["benchmarkStatus"]="INCOMPLETE";manifest["benchmarkIssue"]=str(exc)
        print("\nBENCHMARK INCOMPLETE:",exc,"\nFull strategy recovery results remain valid; obtain verified index history before interpreting comparison.",flush=True)
    pd.DataFrame(all_e).to_csv(out/"episodes.csv",index=False);pd.DataFrame(all_c).to_csv(out/"threshold_crossings.csv",index=False)
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2))
    print("\nResearch output:",out,flush=True);print("Production unchanged.",flush=True)
if __name__=="__main__":main()
