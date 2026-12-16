"""V4 Protect: research-only RS50 experiments; no broker, account or web writes."""
import argparse, functools, inspect, json, math, os, sys
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
import trinity_drawdown_frontier as f

# Prespecified one-factor tests; combinations are explicitly exploratory.
CASES = {
    "RS50_CONTROL": (),
    "FIXED_75": ("fixed75",),
    "FIXED_60": ("fixed60",),
    "VOL_MILD": ("vol_mild",),
    "VOL_STRONG": ("vol_strong",),
    "ATR_MILD": ("atr_mild",),
    "ATR_STRONG": ("atr_strong",),
    "LOSS_EARLY": ("loss",),
    "BREADTH_5": ("breadth5",),
    "BREADTH_10": ("breadth10",),
    "BREADTH_20": ("breadth20",),
    "CORR_60": ("corr",),
    "EMA10_WEAK": ("ema10",),
    "VOL_ATR": ("vol_mild","atr_mild"),
    "VOL_BREADTH": ("vol_mild","breadth10"),
    "VOL_ATR_BREADTH": ("vol_mild","atr_mild","breadth10"),
}

def inputs(app, records, sessions, features):
    cache = pd.read_pickle(app/"prices_hlc.pkl")
    c = cache["close"].sort_index().loc[:f.END]
    h,l = cache["high"].reindex_like(c),cache["low"].reindex_like(c)
    c = c.where(np.isfinite(c)&(c>0)&np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0))
    h,l=h.where(c.notna()),l.where(c.notna())
    from eligible_breadth import read_eligible
    eligible,_=read_eligible()
    names=sorted({s for d in sessions for s in records[d]["marks"]})
    daily=c.pct_change(fill_method=None)
    market=daily[sorted(set(eligible).intersection(c.columns))].mean(axis=1)
    vol=market.rolling(20,min_periods=20).std()
    # Compare to prior 252 daily volatility observations, never future data.
    ref=vol.shift(1).rolling(252,min_periods=120).median()
    ratio=(vol/ref.replace(0,np.nan)).reindex(pd.to_datetime(sessions)).to_numpy()
    # ATR benchmark uses all currently eligible stocks, not a universe
    # selected by knowing which symbols become candidates later.
    universe=sorted(set(eligible).intersection(c.columns))
    prev=c.shift(1)
    tr=np.maximum(h-l,np.maximum((h-prev).abs(),(l-prev).abs()))
    atr_all=(tr.rolling(14,min_periods=14).mean()/c).replace([np.inf,-np.inf],np.nan)
    median_atr=atr_all[universe].where(atr_all[universe]>0).median(axis=1)
    atr=atr_all[names]
    c=c[names]
    e10=c.ewm(span=10,adjust=False,min_periods=10).mean()
    dates=pd.to_datetime(sessions)
    a=atr.reindex(dates).to_numpy(float)
    e=e10.reindex(dates).to_numpy(float)
    ret=daily[names].to_numpy(float)
    dayindex=c.index.get_indexer(dates)
    idx={s:i for i,s in enumerate(names)}
    didx={d:i for i,d in enumerate(sessions)}
    b=np.array([features[d]["breadth"] for d in sessions],float)
    changes={n:np.r_[np.full(n,np.nan),b[n:]-b[:-n]] for n in (5,10,20)}
    med=median_atr.reindex(dates).to_numpy(float)
    @functools.lru_cache(maxsize=200000)
    def corr(i,j,k):
        end=dayindex[i]+1
        x,y=ret[max(0,end-60):end,j],ret[max(0,end-60):end,k]
        ok=np.isfinite(x)&np.isfinite(y)
        if ok.sum()<40 or np.std(x[ok])==0 or np.std(y[ok])==0:return np.nan
        return float(np.corrcoef(x[ok],y[ok])[0,1])
    return dict(a=a,e=e,ratio=ratio,b=b,changes=changes,med=med,idx=idx,didx=didx,corr=corr)

def factor(rules, data, d, s, pos, pending, losses):
    i=data["didx"][d]; j=data["idx"][s]; scale=1.
    if "fixed75" in rules:scale*=.75
    if "fixed60" in rules:scale*=.60
    v=data["ratio"][i]
    if "vol_mild" in rules:
        scale*=.75 if not np.isfinite(v) or v>1.75 else .85 if v>1.25 else 1.
    if "vol_strong" in rules:
        scale*=.5 if not np.isfinite(v) or v>1.75 else .75 if v>1.25 else 1.
    if "atr_mild" in rules or "atr_strong" in rules:
        a,m=data["a"][i,j],data["med"][i]
        # Risk-discount each new slot independently; do not overweight quiet stocks.
        q=min(1.,m/a) if np.isfinite(a) and a>0 and np.isfinite(m) else .75
        scale*=max(.75,q) if "atr_mild" in rules else max(.5,q)
    if "loss" in rules:
        scale*=1. if losses<2 else .75 if losses==2 else .5 if losses<5 else .25
    for n in (5,10,20):
        if "breadth"+str(n) in rules:
            delta=data["changes"][n][i]
            scale*=.75 if not np.isfinite(delta) or delta<=-15 else 1.
    if "corr" in rules:
        values=[]
        for other in set(pos)|{x[0] for x in pending}:
            k=data["idx"][other]
            values.append(data["corr"](i,min(j,k),max(j,k)))
        if any(np.isfinite(x) and x>=.70 for x in values):scale*=.75
    return scale

def stop_level(rules,data,d,s,p,v,e20,e30):
    if p["slow"]:return e30
    if "ema10" in rules and v<p["entry"]:
        i=data["didx"][d]; j=data["idx"][s]
        e=data["e"][i,j]; delta=data["changes"][10][i]
        if np.isfinite(delta) and delta<=-15 and np.isfinite(e):return max(e,e20)
    return e20

def make(tm,cost,yield_,rules,data):
    src=inspect.getsource(tm.replay)
    scope=dict(vars(tm));scope.update(COST=cost,CASH=yield_,RULES=rules,DATA=data,factor=factor,stop_level=stop_level)
    patches=[
      ("rows=[];last=None","rows=[];last=None;losses=0"),
      ("            if streak>=5:until=i+10;streak=0",
       "            losses=losses+1 if net<p['paid'] else 0\n            if streak>=5:until=i+10;streak=0"),
      ("if v<(e30 if p['slow'] else e20):exits.append(s)",
       "if v<stop_level(RULES,DATA,d,s,p,v,e20,e30):exits.append(s)"),
      ("            budget=min(equity*(1/6 if i<until else 1/3),reserved);pending.append((s,sector,budget));sectors.add(sector);reserved-=budget",
       "            native=1/3 if 'loss' in RULES else (1/6 if i<until else 1/3)\n            budget=min(equity*native*factor(RULES,DATA,d,s,pos,pending,losses),reserved)\n            if budget<=1e-9:continue\n            pending.append((s,sector,budget));sectors.add(sector);reserved-=budget")
    ]
    for a,b in patches:
        f.require(src.count(a)==1,"Production replay anchor changed: "+a)
        src=src.replace(a,b,1)
    exec(compile(src,"<V4 replay>","exec"),scope)
    return scope["replay"]

def summary(rows):
    m=f.stats(rows)
    series=pd.Series([r[1] for r in rows],index=pd.to_datetime([r[0] for r in rows]))
    prev=100.;annual={}
    for y,g in series.groupby(series.index.year):
        annual[str(y)]=100*(g.iloc[-1]/prev-1);prev=g.iloc[-1]
    underwater=0;longest=0;peak=100.
    for val in series:
        peak=max(peak,val)
        underwater=underwater+1 if val<peak-1e-9 else 0
        longest=max(longest,underwater)
    m.update(worstYearPct=min(annual.values()),longestUnderwaterSessions=longest,annual=annual,year2025=annual.get("2025"),year2026=annual.get("2026"))
    return m

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"))
    p.add_argument("--out",default=str(Path.home()/"Trinity/research"))
    args=p.parse_args()
    app=Path(args.app).resolve();os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    f.require((tm.COST,tm.CASH,tm.TRIGGER)==(.005,.06,.075),"Production rules changed")
    records,sessions,manifest,features=f.history(app,app/"prices_hlc.pkl")
    data=inputs(app,records,sessions,features)
    f.require(all(f.sha(path)==digest for path,digest in manifest["inputSHA256"].items()),"Research input changed during read")
    rs50={d:{"marks":records[d]["marks"],"ranked":f.reorder(records[d]["ranked"],features[d]["rank"],("rs",.5))} for d in sessions}
    native,why=tm.replay(rs50,sessions)
    f.require(not why and len(native)==len(sessions),"RS50 control failed: "+why)
    control,why=make(tm,.005,.06,(),data)(rs50,sessions)
    f.require(not why and control==native,"V4 control daily parity failed")
    m=f.stats(native)
    print("RS50 control:",m["cagrPct"],m["maxDDPct"],flush=True)
    f.require(abs(m["cagrPct"]-85.43)<.006 and abs(m["maxDDPct"]+23.48)<.006,
              "Historical baseline changed: recover frozen inputs; no comparable results issued")
    print("PASS: exact native RS50 daily replay and historical baseline",flush=True)
    windows={"FULL":sessions,"2025_26_FRESH":[d for d in sessions if d>="2025-01-01"]}
    for y in range(2021,2025):
        for month in (1,7):
            t=pd.Timestamp(year=y,month=month,day=1);end=t+pd.DateOffset(years=2)-pd.Timedelta(days=1)
            days=[d for d in sessions if str(t.date())<=d<=str(end.date())]
            if len(days)>200 and end<=pd.Timestamp(f.END):windows[str(t.date())]=days
    out=Path(args.out).expanduser().resolve()/("v4-protect-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    f.require(not out.is_relative_to(app),"Research output must not be inside production app")
    out.mkdir(parents=True,exist_ok=False)
    manifest.update(cases=CASES,runnerSHA256=f.sha(__file__),helperSHA256=f.sha(f.__file__),
        notes=["All rules are signal-close observations with next-close trades.",
        "ATR discounts new slots, not full equal-risk rebalancing. Exposure can drift.",
        "Early loss rule replaces original five-loss sizing; other rules retain it.",
        "Breadth down >=15 percentage points reduces new size; recovery restores normal size immediately.",
        "EMA10 only for losing positions before permanent EMA30 switch, in deteriorating breadth.",
        "Overlapping retrospective windows are not an independent holdout. No live guarantees."])
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2,allow_nan=False))
    result=[]
    for cost in (.005,.01):
        for cash in (.06,0.):
            for name,rules in CASES.items():
                run=make(tm,cost,cash,rules,data)
                for window,days in windows.items():
                    rows,why=run(rs50,days)
                    valid=not why and len(rows)==len(days)
                    row=dict(name=name,costPct=cost*100,cashYieldPct=cash*100,window=window,valid=valid)
                    if valid:
                        row.update(summary(rows))
                        if window=="FULL":pd.DataFrame(rows,columns=["date","equity","holdings","cash"]).to_csv(out/f"equity_{name}_{cost}_{cash}.csv",index=False)
                    else:row["reason"]=why or "Incomplete"
                    result.append(row)
            pd.DataFrame(result).to_csv(out/"comparison.csv",index=False)
            print("Completed costs",cost,"cash yield",cash,flush=True)
    df=pd.DataFrame(result)
    full=df[(df.window=="FULL")&(df.costPct==.5)&(df.cashYieldPct==6)&df.valid].copy()
    cols=["name","cagrPct","maxDDPct","calmar","lateCagrPct","lateDDPct","year2025","year2026","worstYearPct","longestUnderwaterSessions"]
    print("\nSTANDARD CASE\n"+full[cols].sort_values("calmar",ascending=False).to_string(index=False,float_format=lambda x:f"{x:.2f}"),flush=True)
    robust=[]
    for name,g in df.groupby("name"):
        if len(g)!=4*len(windows) or not g.valid.all():continue
        a=g[g.window=="FULL"]
        robust.append(dict(name=name,minFullCAGR=a.cagrPct.min(),worstDD=g.maxDDPct.min(),minWindowCAGR=g.cagrPct.min()))
    robust=pd.DataFrame(robust)
    robust.to_csv(out/"robust.csv",index=False)
    print("\nSTRESS TEST: all windows, costs and cash yields\n"+robust.sort_values("minFullCAGR",ascending=False).to_string(index=False,float_format=lambda x:f"{x:.2f}"),flush=True)
    print("Results:",out,flush=True)
    print("Production unchanged. No strategy promoted.",flush=True)

if __name__=="__main__":main()
