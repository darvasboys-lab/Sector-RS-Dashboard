"""Trinity drawdown-first research. Read-only production inputs; all outputs isolated."""
import argparse, hashlib, inspect, json, math, os, sys, time
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd

START="2020-12-07"
END="2026-12-11"
CAPITAL=3_000_000.
def require(test,msg):
    if not test:raise RuntimeError(msg)
def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def history(app,cache_path):
    from sector_catchup import build
    from top_one_ema20_research import dashboard_rank
    from strategy_g_panel import explain_ranked
    from recommendation_journal import read_js,macro_snapshot
    from eligible_breadth import read_eligible
    import trinity_v2_feed as tm
    paths=[cache_path,app/"sectors.csv",app/"macro_data.js",app/"eligibility_data.js"]
    fingerprints={str(p):sha(p) for p in paths}
    code={n:sha(app/n) for n in ("sector_catchup.py","top_one_ema20_research.py","strategy_g_panel.py","recommendation_journal.py","trinity_v2_feed.py","eligible_breadth.py")}
    cache=pd.read_pickle(cache_path)
    raw=cache["close"].sort_index()
    require(raw.index.is_unique and raw.columns.is_unique,"Duplicate bars or symbols")
    require(pd.Timestamp(START) in raw.index and pd.Timestamp(END) in raw.index,"Exact historical start/end unavailable")
    require(raw.index.min()<=pd.Timestamp(START)-pd.Timedelta(days=400),"Insufficient pre-period warmup")
    sliced={k:v.loc[v.index<=pd.Timestamp(END)] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
    c=sliced["close"].sort_index();h=sliced["high"].reindex_like(c);l=sliced["low"].reindex_like(c)
    c=c.where(np.isfinite(c)&(c>0)&np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0))
    mapping_df=pd.read_csv("sectors.csv")
    mapping=dict(zip(mapping_df.Symbol.str.strip().str.upper(),mapping_df.Sector.str.strip()))
    allowed,asof=read_eligible();eligible=set(allowed)
    require(bool(eligible),"No eligible stocks")
    macro=read_js("macro_data.js","MACRO_DATA")
    print("Building historical candidates with installed scanner; inputs are read-only.",flush=True)
    radar=build(sliced,mapping,eligible,asof,snapshot_limit=None)
    days=c.loc[START:END].index
    sessions=[str(t.date()) for t in days]
    choices={};details={};symbols=set()
    for d in sessions:
        require(d in radar["dates"],"Missing historical scanner session "+d)
        ms=macro_snapshot(d,macro)
        rows=dashboard_rank(radar["dates"][d]["rows"],ms,eligible)
        ranked=tm.ranked([explain_ranked(r,ms,i) for i,r in enumerate(rows,1)])
        choices[d]=[{"symbol":r["symbol"],"sector":r["sector"]} for r in ranked]
        details[d]={r["symbol"]:r for r in ranked}
        symbols.update(r["symbol"] for r in ranked)
    # Preserve the previous study's breadth definition exactly.
    ec=c[sorted(eligible.intersection(c.columns))]
    breadth=(100*((ec>ec.ewm(span=20,adjust=False,min_periods=20).mean())&ec.notna()).sum(axis=1)/ec.notna().sum(axis=1).replace(0,np.nan)).loc[days]
    del radar,cache,sliced,h,l,raw,ec
    require(bool(symbols),"No historical candidates")
    names=sorted(symbols);c=c[names]
    e20=c.ewm(span=20,adjust=False,min_periods=20).mean().loc[days]
    e30=c.ewm(span=30,adjust=False,min_periods=30).mean().loc[days]
    arr=c.loc[days].to_numpy(float);a20=e20.to_numpy(float);a30=e30.to_numpy(float)
    valid=np.isfinite(arr)&np.isfinite(a20)&np.isfinite(a30)&(arr>0)&(a20>0)&(a30>0)
    records={};features={}
    for i,d in enumerate(sessions):
        marks={names[j]:[float(arr[i,j]),float(a20[i,j]),float(a30[i,j])] for j in np.flatnonzero(valid[i])}
        records[d]={"marks":marks,"ranked":[r for r in choices[d] if r["symbol"] in marks]}
        features[d]={"rank":details[d],"breadth":float(breadth.iloc[i])}
    require(all(sha(p)==fingerprints[str(p)] for p in paths),"Input changed during read; retry with a frozen snapshot")
    require(all(sha(app/n)==h for n,h in code.items()),"Active research source changed during read")
    manifest=dict(period=[START,END],sessions=len(sessions),candidateSymbols=len(symbols),eligibleCount=len(eligible),eligibilityAsOf=asof,inputSHA256=fingerprints,sourceSHA256=code,
                  rankingSHA256=hashlib.sha256(json.dumps(choices,sort_keys=True).encode()).hexdigest(),
                  limitations=["Historical candidates reconstructed with the installed scanner and available eligibility/sector/macro data; not guaranteed point-in-time or survivorship-free.",
                  "Uses the specified local adjusted HLC cache; historical suspensions, corrections and exchange sessions depend on that source. No missing held/fill marks are silently bridged.",
                  "The control is the current production replay, not a previously reported research CAGR. Fractional units, 6% cash yield, next-close fills, estimated costs and no taxes.",
                  "All historical periods are exploratory; 2025–2026 is a continuous-path diagnostic, not a pristine unseen holdout."])
    print("Prepared",len(sessions),"sessions,",len(symbols),"ranked symbols | eligibility",asof,flush=True)
    return records,sessions,manifest,features

def tier(r):
    return 0 if r["state"]=="ready" else 1 if r["state"]=="emerging" and r.get("earlyPlan") else 2 if r["state"]=="watch" else 3 if r["state"]=="emerging" else 4

def reorder(row,info,rule):
    if rule[0] not in ("rank","rs"):return row
    def key(x):
        r=info[x["symbol"]];t=tier(r);p=r["priority"]
        if rule[0]=="rank":
            # Best tier receives the stated bonus, scaled linearly to zero
            # at independent; not five bonus points per tier.
            return (-(p+rule[1]*(4-t)/4),-p,-r["reason"]["score"],-r["rs"],r["symbol"])
        parts=r["reason"]["parts"];w=rule[1]
        p=np.clip(parts["rs"]/.40*w+(parts["peers"]+parts["respect"]+parts["stability"])/.60*(1-w)+parts["macro"],0,100)
        return (t,-p,-r["reason"]["score"],-r["rs"],r["symbol"])
    return sorted(row,key=key)


# Prespecified small grid. Scale only NEW entries; existing holdings are
# never sold simply to enforce an exposure target. Exposure can drift.
WEIGHTS=(40,45,50)
CAPS=(.10,.20,.30,.40,.50,.60,.75,1.)
MODES={
    "FIXED":(),
    "BREADTH":(40,60,.50,.75),
    "BREADTH_MILD":(35,55,.70,.85),
    "DD_LADDER":(.05,.10,.15),
    "BREADTH_DD":(40,60,.50,.75),
}
COSTS=(.005,.01)
YIELDS=(0.,.06)
CEILINGS=(5.,7.5,10.,12.5,15.,20.,25.)

def cases():
    result=[]
    for w in WEIGHTS:
        for cap in CAPS:result.append((w,cap,"FIXED"))
        for cap in (.40,.60,.75,1.):
            for mode in ("BREADTH","BREADTH_MILD","DD_LADDER","BREADTH_DD"):result.append((w,cap,mode))
    return result+[(40,0.,"FIXED")]

def size_factor(cap,mode,breadth,dd):
    x=cap
    if mode in ("BREADTH","BREADTH_MILD","BREADTH_DD"):
        lo,hi,low,mid=MODES[mode]
        # Unknown breadth is conservative, not a guessed market observation.
        x*=1. if np.isfinite(breadth) and breadth>=hi else mid if np.isfinite(breadth) and breadth>=lo else low
    if mode in ("DD_LADDER","BREADTH_DD"):
        # From the actual historical high-water mark; no future information.
        # Retain a nonzero allocation so recovery is possible.
        x*=.25 if dd>=.15 else .50 if dd>=.10 else .75 if dd>=.05 else 1.
    return x

def make_replay(tm,cost,cash_yield,cap,mode,features,modified=True):
    src=inspect.getsource(tm.replay)
    scope=dict(vars(tm));scope.update(COST=cost,CASH=cash_yield,CAP=cap,MODE=mode,FEATURES=features,size_factor=size_factor)
    if modified:
        patches=[
          ("rows=[];last=None","rows=[];last=None;peak_equity=100."),
          ("        sectors={p['sector'] for p in pos.values()};reserved=cash",
           """        peak_equity=max(peak_equity,equity)
        dd=1-equity/peak_equity
        factor=size_factor(CAP,MODE,FEATURES[d]["breadth"],dd)
        sectors={p['sector'] for p in pos.values()};reserved=cash"""),
          ("            budget=min(equity*(1/6 if i<until else 1/3),reserved);pending.append((s,sector,budget));sectors.add(sector);reserved-=budget",
           """            budget=min(equity*(1/6 if i<until else 1/3)*factor,reserved)
            if budget<=1e-9:continue
            pending.append((s,sector,budget));sectors.add(sector);reserved-=budget""")]
        for a,b in patches:
            require(src.count(a)==1,"Production replay anchor changed: "+a)
            src=src.replace(a,b,1)
    exec(compile(src,"<drawdown research replay>","exec"),scope)
    return scope["replay"]

def stats(rows):
    dates=pd.to_datetime([r[0] for r in rows])
    eq=np.array([100.]+[r[1] for r in rows],float)
    require(np.isfinite(eq).all() and (eq>0).all(),"Invalid equity")
    years=(dates[-1]-dates[0]).days/365.2425
    cagr=100*((eq[-1]/100)**(1/years)-1)
    dd=100*np.min(eq/np.maximum.accumulate(eq)-1)
    late=np.flatnonzero(dates>=pd.Timestamp("2025-01-01"))
    tail=np.r_[eq[late[0]],eq[late+1]] if len(late) else eq
    tyears=(dates[-1]-dates[max(0,late[0]-1)]).days/365.2425 if len(late) else years
    cash_pct=np.array([100*r[3]/r[1] for r in rows])
    # Account-level end-of-day cash includes unallocated and available cash.
    return dict(cagrPct=float(cagr),maxDDPct=float(dd),calmar=float(cagr/-dd) if dd<0 else None,
        finalCapital=float(eq[-1]*CAPITAL/100),averageCashPct=float(cash_pct.mean()),
        lateCagrPct=float(100*((tail[-1]/tail[0])**(1/tyears)-1)) if tyears>0 else None,
        lateDDPct=float(100*np.min(tail/np.maximum.accumulate(tail)-1)))

def name(w,cap,mode):return f"RS{w}_{int(round(100*cap)):03d}_{mode}"

def run_suite(tm,records,sessions,features,scenarios,weights,out):
    ordered={}
    for w in weights:
        rule=("control",) if w==40 else ("rs",w/100)
        ordered[w]={d:{"marks":records[d]["marks"],"ranked":reorder(records[d]["ranked"],features[d]["rank"],rule)} for d in sessions}
    windows=[("FULL",sessions)]
    for y in range(2021,2025):
        for month in (1,7):
            t=pd.Timestamp(year=y,month=month,day=1);end=t+pd.DateOffset(years=2)-pd.Timedelta(days=1)
            if end>pd.Timestamp(END):continue
            days=[d for d in sessions if str(t.date())<=d<=str(end.date())]
            if len(days)>200:windows.append((str(t.date()),days))
    late=[d for d in sessions if d>="2025-01-01"]
    windows.append(("2025_26_FRESH",late))
    results=[];equities=[]
    for cost in COSTS:
        for cy in YIELDS:
            for w,cap,mode in scenarios:
                run=make_replay(tm,cost,cy,cap,mode,features)
                for label,days in windows:
                    rows,why=run(ordered[w],days)
                    r=dict(name=name(w,cap,mode),weight=w,entryScale=cap,mode=mode,costPct=100*cost,cashYieldPct=100*cy,window=label,valid=not why and len(rows)==len(days))
                    if r["valid"]:
                        r.update(stats(rows))
                        if label=="FULL":
                            equities.extend(dict(name=r["name"],costPct=100*cost,cashYieldPct=100*cy,date=d,equity=v*CAPITAL/100,cash=c*CAPITAL/100) for d,v,_,c in rows)
                    else:r["reason"]=why or "Incomplete replay"
                    results.append(r)
            print(f"Completed {cost*100:.1f}% costs / {cy*100:.0f}% cash yield | {len(scenarios)} rules x {len(windows)} periods",flush=True)
            pd.DataFrame(results).to_csv(out/"comparison.partial.csv",index=False)
    df=pd.DataFrame(results);df.to_csv(out/"comparison.csv",index=False)
    pd.DataFrame(equities).to_csv(out/"full_equity.csv",index=False)
    return df,len(windows)

def frontier(df,nwindows):
    rows=[]
    full=df[(df.window=="FULL")&df.valid]
    for (cost,cy),g in full.groupby(["costPct","cashYieldPct"]):
        for ceiling in CEILINGS:
            f=g[g.maxDDPct>=-ceiling]
            if len(f):
                b=f.sort_values(["cagrPct","maxDDPct","name"],ascending=[False,False,True]).iloc[0]
                rows.append(dict(scope="FULL_ONLY",costPct=cost,cashYieldPct=cy,ceiling=ceiling,name=b["name"],cagr=b.cagrPct,dd=b.maxDDPct,averageCash=b.averageCashPct))
    # More conservative frontier: every independent window, both costs,
    # and both cash assumptions must satisfy the ceiling. Select by the
    # minimum full-period CAGR across these assumptions, not best case.
    for ceiling in CEILINGS:
        candidates=[]
        for key,g in df.groupby("name"):
            if len(g)!=len(COSTS)*len(YIELDS)*nwindows or not g.valid.all():continue
            if g.maxDDPct.min()<-ceiling:continue
            f=g[g.window=="FULL"]
            candidates.append((float(f.cagrPct.min()),float(g.maxDDPct.min()),key,float(f.averageCashPct.mean()),float(f.cagrPct.max())))
        if candidates:
            c,dd,key,ac,hi=max(candidates)
            rows.append(dict(scope="ALL_WINDOWS_BOTH_COSTS_YIELDS",ceiling=ceiling,name=key,cagr=c,dd=dd,averageCash=ac,bestFullCagr=hi))
        else:rows.append(dict(scope="ALL_WINDOWS_BOTH_COSTS_YIELDS",ceiling=ceiling,name="NONE"))
    return pd.DataFrame(rows)

def main():
    p=argparse.ArgumentParser();p.add_argument("--app",default=str(Path.home()/"Trinity/v2/current/app"))
    args=p.parse_args();app=Path(args.app).resolve();os.chdir(app);sys.path.insert(0,str(app));sys.dont_write_bytecode=True
    import trinity_v2_feed as tm
    require(tm.COST==.005 and tm.CASH==.06 and tm.TRIGGER==.075,"Production parameters changed")
    records,sessions,manifest,features=history(app,app/"prices_hlc.pkl")
    prior=Path.home()/"Trinity/research/v3-discovery-20261215-195223/report.json"
    if prior.is_file():
        old=json.loads(prior.read_text())["inputs"]
        require(old["inputSHA256"]==manifest["inputSHA256"] and old["rankingSHA256"]==manifest["rankingSHA256"],"Prior inputs changed; recover frozen research inputs")
    baseline,why=tm.replay(records,sessions)
    require(not why and len(baseline)==len(sessions),"Invalid native control: "+why)
    test,why=make_replay(tm,.005,.06,1.,"FIXED",features)(records,sessions)
    require(not why and test==baseline,"Exact daily control parity failed")
    m=stats(test);require(abs(m["cagrPct"]-65.13)<.006 and abs(m["maxDDPct"]+25.78)<.006,"Prior control not reproduced")
    test,why=make_replay(tm,.005,.06,1.,"BREADTH",features)(records,sessions)
    m=stats(test);require(not why and abs(m["cagrPct"]-43.06)<.006 and abs(m["maxDDPct"]+19.15)<.006,"Prior breadth control not reproduced")
    for w,expected in [(45,81.81),(50,85.43)]:
        rr={d:{"marks":records[d]["marks"],"ranked":reorder(records[d]["ranked"],features[d]["rank"],("rs",w/100))} for d in sessions}
        test,why=make_replay(tm,.005,.06,1.,"FIXED",features)(rr,sessions)
        require(not why and abs(stats(test)["cagrPct"]-expected)<.006,"Prior RS result not reproduced")
    print("PASS: V2 daily parity, RS45/50, breadth reproduction",flush=True)
    scenarios=cases()
    out=Path.home()/"Trinity/research"/("drawdown-frontier-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True,exist_ok=False)
    manifest.update(scenarios=scenarios,costs=COSTS,cashYields=YIELDS,drawdownCeilings=CEILINGS,runnerSHA256=sha(Path(__file__).resolve()),
        limitations=manifest["limitations"]+["Entry scale is not a hard equity exposure limit or stop. Existing winners remain on normal EMA exits, and exposure drifts with returns.",
        "Breadth is based on the same current eligible universe as earlier research. Drawdown ladder is based on the observed account high-water mark and changes only new allocations.",
        "0% cash yield and 6% assumed cash yield are scenarios, not promised cash returns. No taxes or additional idle-cash instrument costs.",
        "The all-windows frontier is retrospective and uses overlapping windows; it is a stricter screen, not a guaranteed maximum future loss. Random universe and unseen tests remain necessary."])
    (out/"inputs.json").write_text(json.dumps(manifest,indent=2,allow_nan=False))
    df,nw=run_suite(tm,records,sessions,features,scenarios,WEIGHTS,out)
    f=frontier(df,nw);f.to_csv(out/"frontier.csv",index=False)
    print("\nDRAWDown FRONTIER (CAGR and DD in percent; ALL_WINDOWS uses worst-case assumptions)\n"+f.to_string(index=False,float_format=lambda v:f"{v:.2f}"),flush=True)
    full=df[(df.window=="FULL")&(df.costPct==.5)&(df.cashYieldPct==6)&df.valid].sort_values("maxDDPct",ascending=False)
    print("\nSTANDARD CASE: 0.5% COST / 6% CASH YIELD\n"+full[["name","cagrPct","maxDDPct","averageCashPct","lateCagrPct","lateDDPct"]].to_string(index=False,float_format=lambda v:f"{v:.2f}"),flush=True)
    print("Research output:",out,flush=True)
    print("Production unchanged. Drawdown ceilings are historical screens, not guarantees.",flush=True)
if __name__=="__main__":main()
