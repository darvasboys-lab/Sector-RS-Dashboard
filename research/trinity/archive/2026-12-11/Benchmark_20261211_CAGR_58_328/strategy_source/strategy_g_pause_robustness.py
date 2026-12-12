"""Paired Strategy G loss-pause robustness grid, research only.
Use same candidate path, dates, price marks, costs and 6% cash assumption.
Independent stock-selection alternatives are not independent market samples.
"""
import argparse, hashlib, json, math
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import rotation_g_research as g
from strategy_g_sector_protection import pause_sim, test as protection_test
from strategy_g_stock_robustness import select, split_symbols, SEED
from rotation_portfolio_research import write_json
from top_one_ema20_research import CAPITAL, dashboard_rank
from sector_catchup import build
from eligible_breadth import read_eligible
from recommendation_journal import macro_snapshot, macro_score, rotation_priority, read_js, IST
from smart_shortlist import freshness

OUT=Path("strategy_g_pause_robustness")
GRID=[(n,d) for n in (2,3,4,5,6,7) for d in (3,5,7,10,15,20)]
TARGET=(5,10)
CFG=dict(name="G1_control",weight=1/3,cash_rate=.06)

def good(v):return math.isfinite(v) and v>0

class Engine:
    """Small-array equivalent of original G1 cash and pause engines.
    Original signal ordering, execution, next-close timing, pending entries,
    cash cap, exit iteration order and marking conventions are preserved.
    Validation compares full equity and trade sequence before grid runs.
    """
    def __init__(self,c,e,start,end):
        x=c.loc[start:end]
        self.days=x.index
        self.dates=[str(t.date()) for t in self.days]
        self.names=list(x.columns)
        self.cols={s:i for i,s in enumerate(self.names)}
        self.c=x.to_numpy(dtype=float,copy=True)
        self.e=e.reindex_like(x).to_numpy(dtype=float,copy=True)
        self.interest=[0.]+[math.expm1(math.log1p(.06)*(self.days[i]-self.days[i-1]).days/365.2425) for i in range(1,len(x))]
        self.years=(self.days[-1]-self.days[0]).days/365.2425
        self.monthends=[i for i,d in enumerate(self.dates) if i==len(x)-1 or d[:7]!=self.dates[i+1][:7]]
        self.pre2024=max((i for i,d in enumerate(self.dates) if d<"2024-01-01"),default=-1)
        self.episode=np.array([i for i,d in enumerate(self.dates) if "2021-10-11"<=d<="2022-03-22"])
    def compile(self,choices):
        return [tuple((self.cols[r["symbol"]],r["sector"]) for r in choices.get(d,[])) for d in self.dates]
    def run(self,choices,cost,n=0,pause=0,trace=False):
        c=self.c;e=self.e;half=cost/2
        cash=CAPITAL;pos={};pending=[];sell={};trades=[];streak=0;until=-1
        events=paused=missing=missed=delayed=count=wins=0
        equity=np.empty(len(self.days));invested_pct=0.;interest_total=0.
        holdings=[];cash_curve=[];sell_trace=[]
        for i,row in enumerate(choices):
            gain=cash*self.interest[i];cash+=gain;interest_total+=gain
            price=c[i];ema=e[i]
            for s in list(sell):
                v=float(price[s])
                if not good(v):delayed+=1;continue
                sector,units,paid,mark,entry_i=pos.pop(s)
                net=units*v*(1-half);cash+=net
                count+=1;wins+=int(net>paid)
                streak=streak+1 if net<paid else 0
                if n and streak>=n:
                    until=max(until,i+pause);events+=1;streak=0
                signal=sell.pop(s)
                if trace:trades.append((self.names[s],self.dates[entry_i],self.dates[i],self.dates[signal],net-paid))
            for s,sector,budget in pending:
                v=float(price[s])
                if s in pos or len(pos)>=3 or not good(v) or budget>cash+1e-7:
                    missed+=1;continue
                budget=min(cash,budget)
                if budget<=0:continue
                pos[s]=[sector,budget/(v*(1+half)),budget,v,i]
                cash-=budget
            pending=[]
            for s,p in pos.items():
                v=float(price[s])
                if not good(v):missing+=1;continue
                p[3]=v;em=float(ema[s])
                if not good(em):missing+=1
                if s not in sell and good(em) and v<em:sell[s]=i
            invested=sum(p[1]*p[3]*(1-half) for p in pos.values())
            eq=cash+invested;equity[i]=eq;invested_pct+=invested/eq
            if trace:
                holdings.append(";".join(sorted(self.names[s] for s in pos)))
                cash_curve.append(cash);sell_trace.append(";".join(sorted(self.names[s] for s in sell)))
            if i<until:paused+=1
            if i>=len(choices)-2 or len(pos)>=3 or i<until:continue
            remain=cash;sectors={p[0] for p in pos.values()};slots=3-len(pos)
            for s,sector in row:
                if slots<=0 or remain<=1e-8:break
                if s in pos or sector in sectors:continue
                budget=min((1/3)*eq,remain)
                pending.append((s,sector,budget));sectors.add(sector);slots-=1;remain-=budget
        vals=np.r_[CAPITAL,equity]
        dd=vals/np.maximum.accumulate(vals)-1
        month=equity[self.monthends]
        mr=month/np.r_[CAPITAL,month[:-1]]-1
        ep=equity[self.episode.astype(int, copy=False)]
        under=longest=0
        for v in dd:
            under=under+1 if v<0 else 0;longest=max(longest,under)
        r=dict(finalCapital=float(equity[-1]),cagrPct=float(100*((equity[-1]/CAPITAL)**(1/self.years)-1)),
               maxDrawdownPct=float(100*dd.min()),completedTrades=count,
               winRatePct=100*wins/count if count else None,
               avgCapitalInvestedPct=100*invested_pct/len(choices),cashInterestINR=interest_total,
               recent2024OnwardPct=float(100*(equity[-1]/equity[self.pre2024]-1)) if self.pre2024>=0 else None,
               episodeMaxDDPct=float(100*(ep/np.maximum.accumulate(ep)-1).min()) if len(ep) else None,
               positiveMonths=int((mr>0).sum()),months=len(mr),longestUnderwaterSessions=longest,
               pauseEvents=events,pausedSessions=paused,missingHeldBars=missing,missedEntryFills=missed,delayedExitBars=delayed,
               uniqueOpenNames=sorted(self.names[s] for s in pos))
        if trace:r.update(equity=equity,holdings=holdings,cashCurve=cash_curve,sellTrace=sell_trace,trades=trades)
        return r

def validate(engine,c,e,h,l,o,choices,regimes,start,end,cost,n,d):
    cfg={**CFG}
    if n:cfg.update(loss_limit=n,pause_days=d)
    reference=pause_sim(c,e,h,l,o,choices,regimes,start,end,cost,cfg) if n else g.sim(c,e,h,l,o,choices,regimes,start,end,cost,cfg)
    fast=engine.run(engine.compile(choices),cost,n,d,trace=True)
    np.testing.assert_allclose(fast["equity"],[r["equity"] for r in reference["curve"]],rtol=1e-11,atol=1e-7)
    np.testing.assert_allclose(fast["cashCurve"],[r["cash"] for r in reference["curve"]],rtol=1e-11,atol=1e-7)
    assert fast["holdings"]==[r["holding"] for r in reference["curve"]]
    assert fast["sellTrace"]==[r["exitPending"] for r in reference["curve"]]
    rt=[(r["symbol"],r["entryDate"],r["exitDate"],r["exitSignal"],r["pnl"]) for r in reference["tradeLog"]]
    assert [x[:4] for x in fast["trades"]]==[x[:4] for x in rt]
    np.testing.assert_allclose([x[4] for x in fast["trades"]],[x[4] for x in rt],rtol=1e-10,atol=1e-6)
    for k in ("completedTrades","missingHeldBars","missedEntryFills","delayedExitBars","pauseEvents","pausedSessions"):
        assert fast[k]==reference.get(k,0),(k,fast[k],reference.get(k,0))
    for k in ("cagrPct","maxDrawdownPct","finalCapital","avgCapitalInvestedPct","cashInterestINR"):
        assert math.isclose(fast[k],reference[k],rel_tol=1e-10,abs_tol=1e-7),k
    return fast

def valid_result(r):
    return not any(r[k] for k in ("missingHeldBars","missedEntryFills","delayedExitBars"))

def pair(r,b,family,path,seed,cost,n,d,stage):
    z={**r,"family":family,"path":path,"seed":seed,"costPct":100*cost,"losses":n,"pauseDays":d,"stage":stage,
       "controlCagr":b["cagrPct"],"controlDD":b["maxDrawdownPct"],"controlRecent":b["recent2024OnwardPct"],
       "deltaCagr":r["cagrPct"]-b["cagrPct"],"deltaDD":r["maxDrawdownPct"]-b["maxDrawdownPct"],
       "deltaRecent":r["recent2024OnwardPct"]-b["recent2024OnwardPct"] if r["recent2024OnwardPct"] is not None and b["recent2024OnwardPct"] is not None else None,
       "validPair":valid_result(r) and valid_result(b)}
    return z

def summary(rows):
    # Incomplete pairs remain recorded, but are excluded from percentages.
    a=[r for r in rows if r["validPair"]]
    out=dict(total=len(rows),validPairs=len(a),invalidPairs=len(rows)-len(a))
    if not a:return out
    dc=np.array([r["deltaCagr"] for r in a]);dd=np.array([r["deltaDD"] for r in a]);ca=np.array([r["cagrPct"] for r in a]);dr=np.array([r["maxDrawdownPct"] for r in a])
    q=lambda v:[float(x) for x in np.percentile(v,[5,25,50,75,95])]
    out.update(cagrPercentiles=q(ca),ddPercentiles=q(dr),deltaCagrPercentiles=q(dc),deltaDDPercentiles=q(dd),
               improveCagrPct=float(100*(dc>1e-9).mean()),improveDDPct=float(100*(dd>1e-9).mean()),
               improveBothPct=float(100*((dc>1e-9)&(dd>1e-9)).mean()),
               dd25Pct=float(100*(dr>=-25).mean()),cagr40Pct=float(100*(ca>=40).mean()),
               bothTargetsPct=float(100*((dr>=-25)&(ca>=40)).mean()),
               retain90pctCagrAndImproveDDPct=float(100*((ca>=.9*np.array([r["controlCagr"] for r in a]))&(dd>1e-9)).mean()),
               medianControlCagr=float(np.median([r["controlCagr"] for r in a])),
               medianControlDD=float(np.median([r["controlDD"] for r in a])),
               medianPausedSessions=float(np.median([r["pausedSessions"] for r in a])),
               medianPositiveMonths=float(np.median([r["positiveMonths"] for r in a])))
    return out

def paths(choices,eligible,runs):
    for i in range(runs):
        seed=SEED+i
        for family in ("same_sector","top10","all"):
            yield i,family,f"{family}_{i:04d}",seed,select(choices,family,seed)
        a,b=split_symbols(eligible,seed)
        assert not a&b and a|b==eligible
        for label,half in (("A",a),("B",b)):
            yield i,"half_universe",f"half_{i:04d}_{label}",seed,select(choices,"original",excluded=eligible-half)

def self_test():
    protection_test()
    t=pd.bdate_range("2021-01-01",periods=24)
    x=pd.DataFrame({"A":[100,100,90,80,85,90,85,80,90,95,100,110]*2,"B":[100,105,110,80,90,100]*4,"C":[100.]*24},index=t)
    em=x*0+95
    ch={str(d.date()):[dict(symbol=s,sector=s,state="watch",priority=90) for s in "ABC"] for d in t}
    eng=Engine(x,em,t[0],t[-1])
    for cost in (.005,.01):
        for n,d in ((0,0),(1,3),(2,5),(5,10)):
            validate(eng,x,em,x,x,x,ch,{},t[0],t[-1],cost,n,d)
    print("PASS: fast engine synthetic parity, all daily cash/equity/holdings, trades and pause counters.",flush=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--grid-runs",type=int,default=20,help="Seeds per family for 36 rules; 5 alternate paths per seed")
    ap.add_argument("--target-runs",type=int,default=100,help="Seeds per family for predeclared 5-loss/10-session rule")
    ap.add_argument("--self-test",action="store_true")
    args=ap.parse_args();self_test()
    if args.self_test:return
    if not 2<=args.grid_runs<=args.target_runs<=1000:raise ValueError("Require 2 <= grid-runs <= target-runs <= 1000")
    saved=json.loads((g.OUT/"report.json").read_text(encoding="utf8"))
    prior=next(r for r in saved["results"] if r["name"]=="G1_control" and abs(r["costPct"]-.5)<1e-9)
    start=pd.Timestamp(prior["start"]);end=pd.Timestamp(prior["end"])
    cache=pd.read_pickle("prices_hlc.pkl")
    raw=cache["close"].sort_index();now=datetime.now(IST)
    quality,_=freshness(cache.get("refresh_meta"),str(raw.index[-1].date()),now)
    idx=raw.index if quality["verified"] else raw.index[:-1]
    idx=idx[idx<pd.Timestamp(now.date())] if (now.hour,now.minute)<(15,45) else idx[idx<=pd.Timestamp(now.date())]
    if end not in idx or raw.index[0]>start-pd.Timedelta(days=400):raise ValueError("Original G1 period/warmup unavailable")
    m=pd.read_csv("sectors.csv");mapping=dict(zip(m.Symbol.str.strip().str.upper(),m.Sector.str.strip()))
    allowed,asof=read_eligible();eligible=set(allowed)
    sliced={k:v.loc[v.index<=end] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
    raw=raw.loc[:end];h=sliced["high"].reindex_like(raw);l=sliced["low"].reindex_like(raw)
    c=raw.where(np.isfinite(raw)&(raw>0)&np.isfinite(h)&np.isfinite(l)&(h>=raw)&(l<=raw)&(l>0))
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    o=sliced.get("open");o=o.reindex_like(c) if isinstance(o,pd.DataFrame) else c*float("nan")
    print("Matched period:",start.date(),end.date(),"| eligible",len(eligible),"| asof",asof,flush=True)
    print("Building original G rank once...",flush=True)
    radar=build(sliced,mapping,eligible,asof,snapshot_limit=None)
    macro=read_js("macro_data.js","MACRO_DATA");choices={};regimes={}
    for t in c.loc[start:end].index:
        d=str(t.date());snap=radar["dates"][d];ms=macro_snapshot(d,macro);regimes[d]=snap["regime"]
        choices[d]=[dict(symbol=r["symbol"],sector=r["sector"],state=r["state"],priority=rotation_priority(r,macro_score(r["sector"],ms))) for r in dashboard_rank(snap["rows"],ms,eligible)]
    del radar,cache,sliced,raw
    eng=Engine(c,e,start,end)
    # Validation on full original history and one alternative from each
    # family, at both costs. Not merely aggregate CAGR parity.
    checks=[("original",choices)]
    for i,f,p,s,ch in paths(choices,eligible,1):checks.append((p,ch))
    for label,ch in checks:
        for cost in (.005,.01):
            for n,d in ((0,0),(3,5),(5,10),(7,20)):
                validate(eng,c,e,h,l,o,ch,regimes,start,end,cost,n,d)
        print("Full-history engine parity PASS:",label,flush=True)
    # Frozen input fingerprints: make subsequent data changes detectable.
    hashes={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in ("sectors.csv","eligibility_data.js","macro_data.js","rotation_g_research.py","strategy_g_sector_protection.py","strategy_g_pause_robustness.py","strategy_g_stock_robustness.py") if Path(p).exists()}
    hashes["validatedClose"]=hashlib.sha256(pd.util.hash_pandas_object(c,index=True).values.tobytes()).hexdigest()
    hashes["rankedCandidates"]=hashlib.sha256(json.dumps(choices,sort_keys=True).encode()).hexdigest()
    del c,e,h,l,o,checks
    OUT.mkdir(exist_ok=True)
    rows=[];control_rows=[];fixed=[];grouped=defaultdict(list);target=defaultdict(list)
    def process(ch,family,path,seed,rules,stage):
        cc=eng.compile(ch)
        for cost in (.005,.01):
            b=eng.run(cc,cost)
            control_rows.append({**b,"family":family,"path":path,"seed":seed,"costPct":100*cost})
            for n,d in rules:
                r=eng.run(cc,cost,n,d);z=pair(r,b,family,path,seed,cost,n,d,stage)
                rows.append(z)
                if family=="original":fixed.append(z)
                else:
                    if stage=="grid":grouped[(100*cost,n,d)].append(z)
                    if (n,d)==TARGET:target[100*cost].append(z)
        return
    process(choices,"original","original",None,GRID,"original")
    print("\n=== ORIGINAL RANKING GRID ===",flush=True)
    for z in sorted(fixed,key=lambda x:(x["costPct"],-x["deltaDD"],-x["cagrPct"])):
        print(f"cost {z['costPct']:.2f}% | {z['losses']} losses / {z['pauseDays']:2d} sessions | CAGR {z['cagrPct']:7.2f}% | DD {z['maxDrawdownPct']:7.2f}% | delta CAGR {z['deltaCagr']:+6.2f} | DD improvement {z['deltaDD']:+6.2f} | valid {z['validPair']}",flush=True)
    pd.DataFrame(fixed).to_csv(OUT/"original_grid.csv",index=False)
    print("\n=== PAIRED ALTERNATE STOCK PATHS ===",flush=True)
    for i,family,path,seed,ch in paths(choices,eligible,args.target_runs):
        stage="grid" if i<args.grid_runs else "target_only"
        process(ch,family,path,seed,GRID if stage=="grid" else [TARGET],stage)
        if family=="half_universe" and path.endswith("_B"):
            if (i+1)%5==0 or i+1 in (args.grid_runs,args.target_runs):
                print(f"Seeds {i+1}/{args.target_runs} | alternate paths {(i+1)*5} | completed paired rule tests {len(rows)}",flush=True)
                pd.DataFrame(rows).to_csv(OUT/"paired_runs.partial.csv",index=False)
    grid=[]
    for (cost,n,d),rr in sorted(grouped.items()):
        grid.append(dict(costPct=cost,losses=n,pauseDays=d,family="ALL",**summary(rr)))
        for family in ("same_sector","top10","all","half_universe"):
            grid.append(dict(costPct=cost,losses=n,pauseDays=d,family=family,**summary([r for r in rr if r["family"]==family])))
    target_stats=[]
    for cost,rr in sorted(target.items()):
        for family in ("ALL","same_sector","top10","all","half_universe"):
            s=summary(rr if family=="ALL" else [r for r in rr if r["family"]==family])
            target_stats.append(dict(costPct=cost,family=family,**s))
    def printrow(s):
        if not s["validPairs"]:print("No valid pairs",s,flush=True);return
        print(f"{s.get('losses',5)} losses/{s.get('pauseDays',10):2d} days | {s['family']:13s} | n {s['validPairs']}/{s['total']} | median CAGR {s['cagrPercentiles'][2]:6.2f}% | median DD {s['ddPercentiles'][2]:6.2f}% | delta CAGR {s['deltaCagrPercentiles'][2]:+6.2f} | delta DD {s['deltaDDPercentiles'][2]:+6.2f} | both improve {s['improveBothPct']:5.1f}% | DD improves {s['improveDDPct']:5.1f}% | targets {s['bothTargetsPct']:5.1f}%",flush=True)
    for cost in (.5,1.):
        print(f"\n=== GRID ROBUSTNESS, COST {cost:.2f}% | {args.grid_runs*5} alternate paths per rule ===",flush=True)
        for s in sorted([s for s in grid if s["costPct"]==cost and s["family"]=="ALL"],key=lambda x:-x.get("improveBothPct",-1)):printrow(s)
        print(f"\n=== PREDECLARED 5/10 RULE, COST {cost:.2f}% | {args.target_runs*5} alternate paths ===",flush=True)
        for s in target_stats:
            if s["costPct"]==cost:printrow(s)
    pd.DataFrame(rows).to_csv(OUT/"paired_runs.csv",index=False)
    pd.DataFrame(control_rows).to_csv(OUT/"paired_controls.csv",index=False)
    pd.DataFrame(grid).to_csv(OUT/"grid_summary.csv",index=False)
    pd.DataFrame(target_stats).to_csv(OUT/"target_5loss_10day_summary.csv",index=False)
    write_json(OUT/"report.json",dict(period=[str(start.date()),str(end.date())],eligibilityAsOf=asof,eligibleCount=len(eligible),
       gridSeeds=args.grid_runs,targetSeeds=args.target_runs,pairedRuleTests=len(rows),originalGrid=fixed,gridSummary=grid,targetSummary=target_stats,inputHashes=hashes,
       limitations=["Each fixed rule is paired with no-pause G1 using exactly the same randomized candidate list and assumed 6% annual idle cash, 0.5% and 1% costs. Paths are shared across rules and costs. Different trading trajectories follow naturally from pauses.",
       "Five-loss/ten-session is predeclared here because earlier in-sample tests were promising, not independently discovered or validated. All tests share the same history and current retrospective eligible universe; stock randomization is not out-of-sample time validation.",
       "Pause semantics exactly match prior study: completed losing trades counted in original execution order; non-loss resets streak; trigger session included in pause; already pending purchases may execute on trigger close. Existing holdings exit only on EMA20 break.",
       "Both paired paths must have zero missing held bars, delayed exits and missed fills for aggregate robustness summaries. Invalid pairs retained in raw CSV. This may condition summaries on data coverage; counts disclosed.",
       "Fast engine checked against original full-history reference on original and all five alternate paths at both costs, four settings. Input hashes recorded. No production updates or live orders. Assumed liquid cash yield not actual fund NAV."]))
    partial=OUT/"paired_runs.partial.csv"
    if partial.exists():partial.unlink()
    print("\nReport:",OUT/"report.json","| grid_summary.csv | target_5loss_10day_summary.csv | paired_runs.csv",flush=True)
if __name__=="__main__":main()
