"""Matched-input Strategy G1 + default EMA10 Rider sleeve comparison.
Research only; no production writes, no downloads, no broker orders.
"""
import argparse, hashlib, json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import rotation_g_research as g
import ema10_riders_research as riders
from rotation_portfolio_research import portfolio, write_json
from strategy_g_stock_robustness import select, split_symbols, summarize, SEED
from top_one_ema20_research import CAPITAL, dashboard_rank, valid
from sector_catchup import build
from eligible_breadth import read_eligible
from recommendation_journal import macro_snapshot, macro_score, rotation_priority, read_js, IST
from smart_shortlist import freshness

OUT=Path("g_riders_combined_research")
WEIGHTS=(1.,.75,.5,.25,0.)
MODE=("Riders_3stock_EMA20_exit",3,1/3,True,False)
CFG={"name":"G1_control","weight":1/3}

def metrics(values,days):
    eq=np.r_[CAPITAL,np.asarray(values,dtype=float)]
    assert np.isfinite(eq).all() and (eq>0).all()
    years=(pd.Timestamp(days[-1])-pd.Timestamp(days[0])).days/365.2425
    peak=np.maximum.accumulate(eq);draw=eq/peak-1
    pre=[i for i,d in enumerate(days) if d<"2024-01-01"]
    annual={};last=CAPITAL
    for yr in sorted(set(d[:4] for d in days)):
        i=max(i for i,d in enumerate(days) if d.startswith(yr))
        now=float(eq[i+1]);annual[yr]=100*(now/last-1);last=now
    under=0;longest=0
    for dd in draw:
        under=under+1 if dd<0 else 0;longest=max(longest,under)
    i=int(np.argmin(draw));j=int(np.argmax(eq[:i+1]))
    return dict(finalCapital=float(eq[-1]),cagrPct=float(100*((eq[-1]/CAPITAL)**(1/years)-1)),
                maxDrawdownPct=float(100*draw.min()),
                recent2024OnwardPct=float(100*(eq[-1]/eq[pre[-1]+1]-1)) if pre else None,
                annualReturnsPct=annual,longestUnderwaterSessions=longest,
                drawdownPeakDate=days[max(j-1,0)],drawdownTroughDate=days[max(i-1,0)])

def sleeve_mix(a,b,w):
    """Separate portfolios, initially allocated w and 1-w. No transfers.
    Fractional position units and proportional trading costs allow exact
    linear scaling of independently compounded account values.
    """
    days=[r["date"] for r in a["curve"]]
    assert days==[r["date"] for r in b["curve"]]
    x=np.array([r["equity"] for r in a["curve"]]);y=np.array([r["equity"] for r in b["curve"]])
    vals=w*x+(1-w)*y
    result=metrics(vals,days)
    if w in (0.,1.):
        base=a if w==1. else b
        for key in ("finalCapital","cagrPct","maxDrawdownPct"):
            assert abs(result[key]-base[key])<max(1e-8,abs(base[key])*1e-10),key
    g_inv=np.array([r["invested"] for r in a["curve"]]);r_inv=np.array([r["invested"] for r in b["curve"]])
    result.update(gWeightPct=100*w,riderWeightPct=100*(1-w),
                  finalGWeightPct=float(100*w*x[-1]/vals[-1]),
                  completedTrades=(a["completedTrades"] if w>0 else 0)+(b["completedTrades"] if w<1 else 0),
                  avgCapitalInvestedPct=float(100*np.mean((w*g_inv+(1-w)*r_inv)/vals)),
                  missingHeldBars=(a["missingHeldBars"] if w>0 else 0)+(b["missingHeldBars"] if w<1 else 0),
                  delayedExitBars=(a["delayedExitBars"] if w>0 else 0)+(b["delayedExitBars"] if w<1 else 0))
    curve=[dict(date=d,equity=float(vals[i]),gEquity=float(w*x[i]),riderEquity=float((1-w)*y[i]),
                gWeightPct=float(100*w*x[i]/vals[i])) for i,d in enumerate(days)]
    return result,curve

def overlap(a,b,mapping):
    both=shared=shared_sector=0;counts=[];sx=[];sy=[]
    for x,y in zip(a["curve"],b["curve"]):
        assert x["date"]==y["date"]
        aa=set(filter(None,x["holding"].split(";")));bb=set(filter(None,y["holding"].split(";")))
        if aa and bb:
            both+=1;shared+=bool(aa&bb)
            shared_sector+=bool({mapping.get(s,s) for s in aa}&{mapping.get(s,s) for s in bb})
            counts.append(len(aa&bb))
        sx.append(x["equity"]);sy.append(y["equity"])
    xx=np.diff(np.log(np.r_[CAPITAL,sx]));yy=np.diff(np.log(np.r_[CAPITAL,sy]))
    corr=float(np.corrcoef(xx,yy)[0,1]) if np.std(xx)>0 and np.std(yy)>0 else None
    return dict(dailyReturnCorrelation=corr,bothInvestedDays=both,sharedStockDays=shared,
                sharedSectorDays=shared_sector,sharedStockPctOfBoth=100*shared/both if both else None,
                sharedSectorPctOfBoth=100*shared_sector/both if both else None,
                meanSharedNames=float(np.mean(counts)) if counts else None)

def audit_missing(result,raw,c,e,h,l):
    events=[]
    for row in result["curve"]:
        t=pd.Timestamp(row["date"])
        for s in filter(None,row["holding"].split(";")):
            if valid(float(c.at[t,s])) and valid(float(e.at[t,s])):continue
            vals={}
            for name,frame in (("rawClose",raw),("high",h),("low",l),("validClose",c),("ema20",e)):
                v=float(frame.at[t,s]);vals[name]=v if np.isfinite(v) else None
            events.append(dict(symbol=s,date=row["date"],**vals))
    return events

def run_tests():
    g.tests();riders.self_test()
    days=pd.bdate_range("2020-01-01",periods=5)
    x=pd.DataFrame({"A":[100,110,120,130,140],"B":[100,100,90,100,110],"C":[100]*5},index=days,dtype=float)
    e=x*.9
    a={"2020-01-01":[dict(symbol="A",sector="X",state="watch",priority=90)]}
    b={"2020-01-01":[dict(symbol="B",sector="Y",state="EMA10_rider",priority=100)]}
    start=days[0];end=days[-1]
    aa=g.sim(x,e,x+1,x-1,x,a,{},start,end,.005,CFG)
    bb=portfolio(x,e,b,{},start,end,.005,MODE)
    for w in WEIGHTS:
        r,curve=sleeve_mix(aa,bb,w)
        assert abs(r["finalCapital"]-(w*aa["finalCapital"]+(1-w)*bb["finalCapital"]))<1e-6
        assert all(abs(z["equity"]-z["gEquity"]-z["riderEquity"])<1e-6 for z in curve)
    assert overlap(aa,bb,{"A":"X","B":"Y"})["sharedStockDays"]==0
    print("PASS: unchanged engines, separate sleeves, exact endpoint parity, nonoverlapping stock audit.",flush=True)

def show(r,label):
    print(f"{label:25s} CAGR {r['cagrPct']:7.2f}% | DD {r['maxDrawdownPct']:7.2f}% | INR {r['finalCapital']:12,.2f} | "
          f"2024+ {r['recent2024OnwardPct']:7.2f}% | trades {r['completedTrades']} | missing {r['missingHeldBars']}",flush=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--runs",type=int,default=100,help="Rider seeds per family; 5 x runs total at 0.5% costs")
    ap.add_argument("--self-test",action="store_true")
    args=ap.parse_args();run_tests()
    if args.self_test:return
    if not 2<=args.runs<=1000:raise ValueError("runs must be 2..1000")
    old=json.loads((g.OUT/"report.json").read_text(encoding="utf8"))
    prior=next(r for r in old["results"] if r["name"]=="G1_control" and abs(r["costPct"]-.5)<1e-9)
    start=pd.Timestamp(prior["start"]);end=pd.Timestamp(prior["end"])
    cache=pd.read_pickle("prices_hlc.pkl")
    raw=cache["close"].sort_index();now=datetime.now(IST)
    quality,_=freshness(cache.get("refresh_meta"),str(raw.index[-1].date()),now)
    idx=raw.index if quality["verified"] else raw.index[:-1]
    idx=idx[idx<pd.Timestamp(now.date())] if (now.hour,now.minute)<(15,45) else idx[idx<=pd.Timestamp(now.date())]
    if end not in idx or raw.index[0]>start-pd.Timedelta(days=400):raise ValueError("Original G1 period/warmup not available")
    m=pd.read_csv("sectors.csv");mapping=dict(zip(m.Symbol.str.strip().str.upper(),m.Sector.str.strip()))
    allowed,asof=read_eligible();eligible=set(allowed)
    sliced={k:v.loc[v.index<=end] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
    print("Matched period:",start.date(),"to",end.date(),"| eligibility:",asof,"| symbols:",len(eligible),flush=True)
    raw=raw.loc[:end]
    rchoices,diag=riders.choices_from_cache(raw,mapping,eligible,start,end)
    print("Rider scanner:",diag,flush=True)
    print("Building original G ranking once on identical cache...",flush=True)
    radar=build(sliced,mapping,eligible,asof,snapshot_limit=None)
    h=sliced["high"].reindex_like(raw);l=sliced["low"].reindex_like(raw)
    c=raw.where(np.isfinite(raw)&(raw>0)&np.isfinite(h)&np.isfinite(l)&(h>=raw)&(l<=raw)&(l>0))
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    o=sliced.get("open");o=o.reindex_like(c) if isinstance(o,pd.DataFrame) else c*float("nan")
    macro=read_js("macro_data.js","MACRO_DATA");gchoices={};regimes={}
    for t in c.loc[start:end].index:
        d=str(t.date());snap=radar["dates"][d];ms=macro_snapshot(d,macro);regimes[d]=snap["regime"]
        gchoices[d]=[dict(symbol=r["symbol"],sector=r["sector"],state=r["state"],priority=rotation_priority(r,macro_score(r["sector"],ms))) for r in dashboard_rank(snap["rows"],ms,eligible)]
    del radar,sliced,cache
    assert CFG==next(x for x in g.MODES_G if x["name"]=="G1_control")
    OUT.mkdir(exist_ok=True)
    controls={};mixes=[];overlaps={};missing={}
    for cost in (.005,.01):
        a=g.sim(c,e,h,l,o,gchoices,regimes,start,end,cost,CFG)
        b=portfolio(c,e,rchoices,{},start,end,cost,MODE)
        tag="base" if cost==.005 else "stress"
        controls[tag]=(a,b)
        print(f"\n=== MATCHED SLEEVES | COST {100*cost:.2f}% ===",flush=True)
        for name,r in (("G1",a),("Riders",b)):
            if "recent2024OnwardPct" not in r:
                pre=[x["equity"] for x in r["curve"] if x["date"]<"2024-01-01"]
                r["recent2024OnwardPct"]=100*(r["finalCapital"]/pre[-1]-1) if pre else None
            show(r,name)
            pd.DataFrame(r["tradeLog"]).to_csv(OUT/f"{tag}_{name}_trades.csv",index=False)
            pd.DataFrame(r["curve"]).to_csv(OUT/f"{tag}_{name}_equity.csv",index=False)
        if cost==.005:
            same=abs(a["finalCapital"]-prior["finalCapital"])<.01 and a["completedTrades"]==prior["completedTrades"] and abs(a["maxDrawdownPct"]-prior["maxDrawdownPct"])<1e-7
            print("Saved original G1 parity:", "PASS" if same else "DIFFERENT; use matched current G1",flush=True)
        ov=overlap(a,b,mapping);overlaps[tag]=ov
        print("Daily return and holdings overlap:",ov,flush=True)
        for name,r in (("G1",a),("Riders",b)):
            ev=audit_missing(r,raw,c,e,h,l);missing[f"{tag}_{name}"]=ev
            print(name,"missing held bars (original counter):",r["missingHeldBars"],"| identified marked holdings:",ev,flush=True)
        for w in WEIGHTS:
            r,curve=sleeve_mix(a,b,w)
            label=f"G{round(w*100)}_R{round((1-w)*100)}"
            r.update(label=label,costPct=100*cost,status="INCOMPLETE" if r["missingHeldBars"] or r["delayedExitBars"] else "RESEARCH")
            mixes.append(r)
            pd.DataFrame(curve).to_csv(OUT/f"{tag}_{label}_equity.csv",index=False)
            show(r,label)
            print("  Annual:",{y:round(v,2) for y,v in r["annualReturnsPct"].items()},"| final G weight",round(r["finalGWeightPct"],2),"| longest underwater",r["longestUnderwaterSessions"],"|",r["status"],flush=True)
    # Audit exact missing observations; do not fill invalid prices or
    # splice independently adjusted histories with a different scale.
    write_json(OUT/"missing_bar_audit.json",missing)
    pd.DataFrame(mixes).to_csv(OUT/"mix_comparison.csv",index=False)
    print("\n=== RIDER STOCK SELECTION ROBUSTNESS | 0.50% COST ===",flush=True)
    control=controls["base"][1]
    orig_names={r["symbol"] for r in control["tradeLog"]}|set(control["openPositions"])
    orig_entries={(r["symbol"],r["entryDate"]) for r in control["tradeLog"]}
    pnl=defaultdict(float)
    for tr in control["tradeLog"]:pnl[tr["symbol"]]+=tr["pnl"]
    winners=sorted((s for s in pnl if pnl[s]>0),key=lambda s:(-pnl[s],s))
    results=[];families=defaultdict(list)
    def record(ch,label,family,seed=None):
        r=portfolio(c,e,ch,{},start,end,.005,MODE)
        tr=r.pop("tradeLog");curve=r.pop("curve")
        pre=[z["equity"] for z in curve if z["date"]<"2024-01-01"]
        names={z["symbol"] for z in tr}|set(r["openPositions"]);entries={(z["symbol"],z["entryDate"]) for z in tr}
        r.update(label=label,family=family,seed=seed,
                 recent2024OnwardPct=100*(r["finalCapital"]/pre[-1]-1) if pre else None,
                 uniqueTradedSymbols=len(names),
                 baselineSymbolOverlapPct=100*len(names&orig_names)/len(names) if names else 0.,
                 baselineEntryOverlapPct=100*len(entries&orig_entries)/len(entries) if entries else 0.)
        results.append(r);families[family].append(r)
        return r
    for n in (1,5,10):
        r=record(select(rchoices,"original",excluded=winners[:n]),f"exclude_top_{n}","hindsight")
        show(r,r["label"])
    r=record(select(rchoices,"original",excluded=orig_names),"exclude_all_original","hindsight")
    assert r["baselineSymbolOverlapPct"]==0
    show(r,r["label"])
    for kind in ("same_sector","top10","all"):
        for i in range(args.runs):
            record(select(rchoices,kind,SEED+i),f"{kind}_{i:04d}",kind,SEED+i)
            if (i+1)%10==0 or i+1==args.runs:print(f"{kind}: {i+1}/{args.runs}",flush=True)
    for i in range(args.runs):
        aa,bb=split_symbols(eligible,SEED+i)
        assert not aa&bb
        for key,half in (("A",aa),("B",bb)):
            record(select(rchoices,"original",excluded=eligible-half),f"half_{i:04d}_{key}","half_universe",SEED+i)
        if (i+1)%10==0 or i+1==args.runs:print(f"half pairs: {i+1}/{args.runs}",flush=True)
    summary={}
    for family in ("same_sector","top10","all","half_universe"):
        s=summarize(families[family],control);summary[family]=s
        q=s["cagrPercentiles"]
        print(f"{family:16s} | {s['runs']} runs | P5 {q[0]:.2f}% | median {q[2]:.2f}% | P95 {q[4]:.2f}% | median DD {s['drawdownPercentiles'][2]:.2f}% | positive {s['positivePct']:.1f}% | >=50% {s['above50Pct']:.1f}% | missing-bar runs {s['runsMissingHeldBars']}",flush=True)
    pd.DataFrame(results).to_csv(OUT/"rider_randomized_runs.csv",index=False)
    write_json(OUT/"report.json",dict(start=str(start.date()),end=str(end.date()),eligibilityAsOf=asof,eligibleCount=len(eligible),
       diagnostics=diag,mixes=mixes,overlap=overlaps,missingBarAudit=missing,riderRobustness=summary,
       riderExclusions=families["hindsight"],savedG1Reproduced=same,
       inputHashes={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in ("sectors.csv","eligibility_data.js","macro_data.js","rotation_g_research.py","ema10_riders_research.py","trend_riders.py","sector_catchup.py","recommendation_journal.py") if Path(p).exists()},
       limitations=["Static initial capital sleeves, no transfers or rebalancing. Three positions per active sleeve; up to six positions total; duplicate stocks/sectors across sleeves allowed and explicitly measured. Not a combined three-position strategy.",
       "Exact unchanged G1 and Rider portfolio engine on the same cached prices, dates, eligibility, costs. Saved G1 may not reproduce because original historical inputs are not frozen.",
       "Missing bars audited from end-of-day holdings, not corrected. Original engines may skip or carry stale marks. Incomplete results should not be treated as validated. No fresh downloads.",
       "Current eligible universe applied retrospectively; survivorship and selection bias remain. Randomized runs share history and are not independent trials. Exclusions use hindsight only as a stress diagnostic.",
       "No taxes, leverage, liquidity constraints or independently validated future holdout. Adjusted fractional units and fixed costs; sleeve scaling assumes proportional costs and no minimum order sizes."]))
    print("Report:",OUT/"report.json","| mix_comparison.csv | rider_randomized_runs.csv | missing_bar_audit.json",flush=True)
if __name__=="__main__":main()
