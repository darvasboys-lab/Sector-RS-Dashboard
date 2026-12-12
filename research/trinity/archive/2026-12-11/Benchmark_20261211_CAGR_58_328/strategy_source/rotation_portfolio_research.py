"""Standalone portfolio sizing comparison and exact saved equity drawdown audit.
Uses the current radar without changing its filters, rank, dashboard or journal.
No downloads. Run --audit-only to analyze existing results without rebuilding.
"""
import argparse
import json
import math
import os
from pathlib import Path
from datetime import datetime
from collections import Counter
import numpy as np
import pandas as pd
from top_one_ema20_research import (CAPITAL, OUT as BASE, dashboard_rank,
    simulate as baseline, valid, benchmark, self_test as baseline_test)
from sector_catchup import build
from eligible_breadth import read_eligible
from recommendation_journal import macro_snapshot, macro_score, rotation_priority, read_js, IST
from smart_shortlist import freshness

OUT=Path("rotation_portfolio_research")
MODES=[
    ("A_all_in_top1",1,1.,False,False),
    ("B_half_top1",1,.5,False,False),
    ("C_top2",2,.5,False,False),
    ("D_top3",3,1/3,False,False),
    ("E_top5",5,.2,False,False),
    ("F_breadth_top1",1,1.,False,True),
    ("G_top3_distinct_sectors",3,1/3,True,False),
]

def number(v):
    try:
        v=float(v)
        return v if math.isfinite(v) else None
    except (ValueError,TypeError):return None
def pct(a,b):
    return (a/b-1)*100 if a is not None and b is not None and a>0 and b>0 else None
def fmt(v):
    return "--" if v is None else f"{v:.2f}"
def write_json(path,obj):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,indent=2,allow_nan=False,default=str),encoding="utf8")
    os.replace(tmp,path)
def frame_value(frame,d,s):
    try:return number(frame.at[pd.Timestamp(d),s])
    except (KeyError,TypeError,AttributeError):return None

def audit(curve,trades,cache,label):
    """Decompose the peak-to-trough episode using existing marked equity.
    Daily log changes add exactly across the episode (unless equity is zero).
    Trade overlap is descriptive: full trade P&L need not lie within the DD.
    """
    curve=curve.copy().reset_index(drop=True)
    if curve.empty:raise ValueError("Empty equity curve")
    curve["date"]=curve["date"].astype(str)
    dates=curve["date"].tolist();eq=np.r_[CAPITAL,curve.equity.to_numpy(float)]
    if not np.isfinite(eq).all() or (eq<=0).any():raise ValueError("Invalid equity path")
    peak_path=np.maximum.accumulate(eq)
    dd=eq/peak_path-1
    trough=int(np.argmin(dd))
    peak=int(np.argmax(eq[:trough+1]))
    recovery=next((i for i in range(trough+1,len(eq)) if eq[i]>=eq[peak]),None)
    date_at=lambda i:dates[i-1] if i>0 else dates[0]+" (initial capital)"
    close=cache["close"];op=cache.get("open");low=cache.get("low")
    high=cache.get("high")
    close=close.sort_index()
    h=high.reindex_like(close);l=low.reindex_like(close)
    c=close.where(np.isfinite(close)&(close>0)&np.isfinite(h)&np.isfinite(l)&(h>=close)&(l<=close)&(l>0))
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    records=[]
    for _,r in trades.iterrows():
        symbol=str(r["symbol"]);ed=str(r["entryDate"]);xd=str(r["exitDate"]);sd=str(r["exitSignal"])
        if xd<dates[max(0,peak-1)] or ed>dates[max(0,trough-1)]:continue
        entry=number(r["entry"]);exit=number(r["exit"]);sc=frame_value(c,sd,symbol)
        sigema=frame_value(e,sd,symbol)
        path=c[symbol].loc[ed:sd].dropna() if symbol in c else pd.Series(dtype=float)
        best=float(path.max()) if len(path) else None
        eo=frame_value(op,xd,symbol) if isinstance(op,pd.DataFrame) else None
        # Require genuine and internally consistent open data; never
        # synthesize gaps from HLC or equate next close with an overnight gap.
        lo=frame_value(low,xd,symbol);hi=frame_value(high,xd,symbol)
        if eo is not None and (lo is None or hi is None or not lo<=eo<=hi):eo=None
        records.append(dict(symbol=symbol,entryDate=ed,exitSignal=sd,exitDate=xd,
            state=str(r["state"]),entry=entry,signalClose=sc,signalEMA20=sigema,
            exit=exit,netPct=number(r["netPct"]),pnl=number(r["pnl"]),
            peakCloseBeforeSignal=best,peakToSignalPct=pct(sc,best),
            entryToSignalPct=pct(sc,entry),signalToExitPct=pct(exit,sc),
            signalToExitOpenPct=pct(eo,sc),exitOpenToClosePct=pct(exit,eo),
            signalCloseVsEMA20Pct=pct(sc,sigema),
            heldSessions=number(r.get("heldSessions"))))
    daily=[]
    for i in range(peak+1,trough+1):
        row=curve.iloc[i-1]
        prior=curve.iloc[i-2] if i>1 else None
        daily.append(dict(date=dates[i-1],holdingBefore=str(prior.get("holding","")) if prior is not None else "",
            holdingAfter=str(row.get("holding","")),equityBefore=float(eq[i-1]),equityAfter=float(eq[i]),
            changePct=float((eq[i]/eq[i-1]-1)*100),changeINR=float(eq[i]-eq[i-1]),logReturn=float(np.log(eq[i]/eq[i-1]))))
    losses=[r for r in records if r["netPct"] is not None and r["netPct"]<0]
    # Count consecutive losing completed trades wholly within peak/trough.
    streak=longest=0;factor=1.;worst_streak=0.
    for r in records:
        if r["entryDate"]<dates[max(0,peak-1)] or r["exitDate"]>dates[max(0,trough-1)]:continue
        if r["netPct"] is not None and r["netPct"]<0:
            streak+=1;factor*=1+r["netPct"]/100
            longest=max(longest,streak);worst_streak=min(worst_streak,100*(factor-1))
        else:streak=0;factor=1.
    negative_delays=[r["signalToExitPct"] for r in records if r["signalToExitPct"] is not None and r["signalToExitPct"]<0]
    report=dict(label=label,peakDate=date_at(peak),troughDate=date_at(trough),recoveryDate=date_at(recovery) if recovery is not None else None,
        peakCapital=float(eq[peak]),troughCapital=float(eq[trough]),maxDrawdownPct=float(dd[trough]*100),
        lossINR=float(eq[trough]-eq[peak]),peakToTroughSessions=trough-peak,
        overlappingTrades=len(records),overlappingLosingTrades=len(losses),longestLosingStreakInsideEpisode=longest,
        worstLosingStreakCompoundedPct=worst_streak,exitAfterSignalDeclines=len(negative_delays),
        worstSignalToExitPct=min(negative_delays) if negative_delays else None,
        genuineExitOpenCount=sum(r["signalToExitOpenPct"] is not None for r in records),
        dailyLogReturnSum=float(sum(r["logReturn"] for r in daily)),
        overlappingTradeDetails=records,worstDailyLosses=sorted(daily,key=lambda r:r["changePct"])[:15])
    OUT.mkdir(exist_ok=True)
    pd.DataFrame(records).to_csv(OUT/(label+"_drawdown_trades.csv"),index=False)
    pd.DataFrame(daily).to_csv(OUT/(label+"_drawdown_daily.csv"),index=False)
    write_json(OUT/(label+"_drawdown.json"),report)
    print("\nDRAWDOWN AUDIT:",label,flush=True)
    print(f"Peak {report['peakDate']} INR {eq[peak]:,.2f} -> trough {report['troughDate']} INR {eq[trough]:,.2f} | DD {dd[trough]*100:.2f}% | recovery {report['recoveryDate']}",flush=True)
    print(f"Overlapping trades {len(records)} | losing {len(losses)} | longest completed losing streak inside episode {longest} | worst compounded streak {worst_streak:.2f}% | further declines after exit signal {len(negative_delays)} | genuine exit opens {report['genuineExitOpenCount']}/{len(records)}",flush=True)
    print("Worst daily equity moves (before -> after holding):",flush=True)
    for r in report["worstDailyLosses"][:8]:
        print(r["date"],r["holdingBefore"],"->",r["holdingAfter"],fmt(r["changePct"])+"%",f"INR {r['changeINR']:,.2f}",flush=True)
    print("Worst overlapping completed trades (entire trade; not exact DD contribution):",flush=True)
    for r in sorted(records,key=lambda r:r["netPct"] if r["netPct"] is not None else 0)[:12]:
        print(r["symbol"],r["entryDate"],"->",r["exitDate"],"net",fmt(r["netPct"])+"%","peak->signal",fmt(r["peakToSignalPct"])+"%","signal->exit",fmt(r["signalToExitPct"])+"%","open gap",fmt(r["signalToExitOpenPct"])+"%",flush=True)
    return report

def saved_audit(cache):
    if not all((BASE/n).exists() for n in ("base_equity.csv","base_trades.csv","report.json")):
        print("Previous baseline logs not found; skipping immediate audit.",flush=True);return None
    report=json.loads((BASE/"report.json").read_text(encoding="utf8"))
    prior=next(r for r in report["results"] if abs(r["costPct"]-.5)<1e-9)
    curve=pd.read_csv(BASE/"base_equity.csv",keep_default_na=False)
    trades=pd.read_csv(BASE/"base_trades.csv")
    if abs(float(curve.equity.iloc[-1])-prior["finalCapital"])>.01:raise ValueError("Saved baseline report/equity mismatch")
    out=audit(curve,trades,cache,"saved_all_in")
    if abs(out["maxDrawdownPct"]-prior["maxDrawdownPct"])>1e-7:raise ValueError("Saved baseline drawdown mismatch")
    # Equity is from original logs; signal/open details use current cache
    # and might differ if prices have since been adjusted.
    return prior

def portfolio(close,ema,choices,regimes,start,end,cost,mode):
    name,slots,weight,distinct,adaptive=mode
    days=close.loc[start:end].index
    cash=CAPITAL;pos={};pending=[];sell={};trades=[];curve=[]
    missing=missed=delayed=0;half=cost/2
    for i,t in enumerate(days):
        d=t.strftime("%Y-%m-%d")
        def quote(s):return float(close.at[t,s])
        for s in list(sell):
            p=pos[s];v=quote(s)
            if not valid(v):delayed+=1;continue
            net=p["units"]*v*(1-half);cash+=net
            trades.append(dict(symbol=s,sector=p["sector"],state=p["state"],signal=p["signal"],entryDate=p["entryDate"],exitDate=d,exitSignal=sell.pop(s),entry=p["entry"],exit=v,priority=p["priority"],heldSessions=i-p["i"],netPct=100*(net/p["paid"]-1),pnl=net-p["paid"],exitReason="EMA20 close break"))
            del pos[s]
        for r in pending:
            s=r["symbol"];v=quote(s)
            if s in pos or len(pos)>=slots or not valid(v) or r["budget"]>cash+1e-7:
                missed+=1;continue
            budget=min(r["budget"],cash)
            if budget<=0:continue
            # Cash amount precommitted on prior close; adjusted-price
            # fractional units avoid lot-size / corporate action artifacts.
            pos[s]={**r,"units":budget/(v*(1+half)),"paid":budget,"entry":v,"entryDate":d,"i":i,"mark":v}
            cash-=budget
        pending=[]
        for s,p in pos.items():
            v=quote(s)
            if not valid(v):missing+=1;continue
            p["mark"]=v;e=float(ema.at[t,s])
            if not valid(e):missing+=1
            elif s not in sell and v<e:sell[s]=d
        invested=sum(p["units"]*p["mark"]*(1-half) for p in pos.values())
        equity=cash+invested
        curve.append(dict(date=d,equity=equity,cash=cash,invested=invested,holding=";".join(sorted(pos)),exitPending=";".join(sorted(sell))))
        if i>=len(days)-2 or len(pos)>=slots:continue
        w=weight
        if adaptive:w={"Strong":1.,"Selective":.5,"Weak":0.,"Unknown":0.}.get(regimes.get(d),0.)
        if w<=0:continue
        remaining=cash;sectors={p["sector"] for p in pos.values()};available=slots-len(pos)
        # No daily rebalancing or replacement of held positions. Fill
        # vacant slots with the highest available eligible ranked names.
        for r in choices.get(d,[]):
            if available<=0 or remaining<=1e-8:break
            if r["symbol"] in pos or (distinct and r["sector"] in sectors):continue
            budget=min(w*equity,remaining)
            # Existing positions may drift above target weights. No forced
            # trim, no leverage; new commitments never exceed current cash.
            pending.append({**r,"signal":d,"budget":budget})
            sectors.add(r["sector"]);available-=1;remaining-=budget
    values=np.r_[CAPITAL,[r["equity"] for r in curve]]
    elapsed=(days[-1]-days[0]).days/365.2425
    pn=np.array([r["pnl"] for r in trades],dtype=float)
    ret=np.array([r["netPct"] for r in trades],dtype=float)
    wins=pn[pn>0].sum();loss=-pn[pn<0].sum()
    annual={};prev=CAPITAL
    for yr,g in pd.DataFrame(curve).groupby(lambda i:curve[i]["date"][:4],sort=True):
        v=float(g["equity"].iloc[-1]);annual[yr]=100*(v/prev-1);prev=v
    return dict(mode=name,start=str(days[0].date()),end=str(days[-1].date()),costPct=100*cost,
        finalCapital=float(values[-1]),totalReturnPct=float((values[-1]/CAPITAL-1)*100),
        cagrPct=float(((values[-1]/CAPITAL)**(1/elapsed)-1)*100),
        maxDrawdownPct=float((values/np.maximum.accumulate(values)-1).min()*100),
        completedTrades=len(trades),winRatePct=float((pn>0).mean()*100) if len(pn) else None,
        profitFactor=float(wins/loss) if loss>0 else None,
        avgTradePct=float(ret.mean()) if len(ret) else None,
        worstTradePct=float(ret.min()) if len(ret) else None,
        exposurePct=100*sum(bool(r["holding"]) for r in curve)/len(curve),
        avgCapitalInvestedPct=100*float(np.mean([r["invested"]/r["equity"] for r in curve])),
        missingHeldBars=missing,missedEntryFills=missed,delayedExitBars=delayed,
        openPositions=list(pos),annualReturnsPct=annual,tradeLog=trades,curve=curve)

def test():
    baseline_test()
    dates=pd.bdate_range("2022-01-03",periods=7)
    c=pd.DataFrame({"A":[100,110,120,105,90,91,92],"B":[100]*7,"C":[100]*7},index=dates,dtype=float)
    e=pd.DataFrame({"A":[95,100,105,110,100,99,99],"B":[90]*7,"C":[90]*7},index=dates,dtype=float)
    a=dict(symbol="A",sector="X",state="watch",priority=95)
    b=dict(symbol="B",sector="X",state="watch",priority=94)
    z=dict(symbol="C",sector="Y",state="watch",priority=93)
    d=str(dates[0].date());end=str(dates[-1].date());choices={d:[a,b,z]}
    r=portfolio(c,e,choices,{},d,end,0,MODES[1])
    assert abs(r["finalCapital"]-CAPITAL*(.5+.5*90/110))<1e-6 and r["completedTrades"]==1
    r=portfolio(c,e,choices,{},d,end,0,MODES[-1])
    assert set(r["openPositions"])=={"C"} and r["completedTrades"]==1
    assert all(x["cash"]>=-1e-7 for x in r["curve"])
    r=portfolio(c,e,choices,{d:"Weak"},d,end,0,MODES[5])
    assert r["finalCapital"]==CAPITAL and r["completedTrades"]==0
    print("Portfolio tests passed: half allocation, no duplicate sector, no leverage, weak market cash.",flush=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--audit-only",action="store_true")
    ap.add_argument("--self-test",action="store_true")
    args=ap.parse_args();test()
    if args.self_test:return
    cache=pd.read_pickle("prices_hlc.pkl")
    OUT.mkdir(exist_ok=True)
    prior=saved_audit(cache)
    if args.audit_only:
        print("Audit files:",OUT,flush=True);return
    close=cache["close"].sort_index()
    now=datetime.now(IST);latest=str(close.index[-1].date())
    quality,_=freshness(cache.get("refresh_meta"),latest,now)
    usable=close.index if quality["verified"] else close.index[:-1]
    usable=usable[usable<pd.Timestamp(now.date())] if (now.hour,now.minute)<(15,45) else usable[usable<=pd.Timestamp(now.date())]
    if not len(usable):raise ValueError("No usable sessions")
    # Match the exact original baseline period when available.
    end=pd.Timestamp(prior["end"]) if prior else usable[-1]
    if end>usable[-1]:raise ValueError("Original baseline end is not currently verified in cache")
    start=pd.Timestamp(prior["start"]) if prior else end-pd.DateOffset(years=6)
    if close.index[0]>start-pd.Timedelta(days=400):raise ValueError("Insufficient warmup history")
    mapping=pd.read_csv("sectors.csv")
    mapping=dict(zip(mapping.Symbol.str.strip().str.upper(),mapping.Sector.str.strip()))
    allowed,asof=read_eligible();eligible=set(allowed)
    sliced={k:v.loc[v.index<=end] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
    print("\nRebuilding same full-history recommendation rankings once for all seven tests.",flush=True)
    radar=build(sliced,mapping,eligible,asof,snapshot_limit=None)
    close=sliced["close"].sort_index();h=sliced["high"].reindex_like(close);l=sliced["low"].reindex_like(close)
    close=close.where(np.isfinite(close)&(close>0)&np.isfinite(h)&np.isfinite(l)&(h>=close)&(l<=close)&(l>0))
    ema=close.ewm(span=20,adjust=False,min_periods=20).mean()
    macro=read_js("macro_data.js","MACRO_DATA");choices={};regimes={}
    for t in close.loc[start:end].index:
        d=str(t.date());snap=radar["dates"][d];ms=macro_snapshot(d,macro)
        regimes[d]=snap["regime"]
        choices[d]=[dict(symbol=r["symbol"],sector=r["sector"],state=r["state"],priority=rotation_priority(r,macro_score(r["sector"],ms))) for r in dashboard_rank(snap["rows"],ms,eligible)]
    top={d:rs[0] for d,rs in choices.items() if rs}
    results=[];baseline_match=None
    for cost in (.005,.01):
        for mode in MODES:
            if mode==MODES[0]:
                r=baseline(close,ema,top,start,end,cost)
                r["mode"]=mode[0];r["avgCapitalInvestedPct"]=r["exposurePct"]
                if cost==.005 and prior:
                    baseline_match=abs(r["finalCapital"]-prior["finalCapital"])<.01 and abs(r["maxDrawdownPct"]-prior["maxDrawdownPct"])<1e-7
                    print("Original baseline reproduction:", "PASS" if baseline_match else "DIFFERENT (cache/eligibility/ranking may have changed; compare variants only within this run)",flush=True)
            else:r=portfolio(close,ema,choices,regimes,start,end,cost,mode)
            tag=mode[0]+("_base" if cost==.005 else "_stress")
            pd.DataFrame(r.pop("tradeLog")).to_csv(OUT/(tag+"_trades.csv"),index=False)
            pd.DataFrame(r.pop("curve")).to_csv(OUT/(tag+"_equity.csv"),index=False)
            results.append(r)
            print(f"{mode[0]:26s} cost {cost*100:.2f}% | CAGR {r['cagrPct']:7.2f}% | DD {r['maxDrawdownPct']:7.2f}% | INR {r['finalCapital']:12,.2f} | trades {r['completedTrades']:3d} | avg capital invested {r['avgCapitalInvestedPct']:.1f}% | missing bars {r['missingHeldBars']}",flush=True)
            print("  Annual:",{y:round(v,2) for y,v in r["annualReturnsPct"].items()},flush=True)
    report=dict(initialCapital=CAPITAL,eligibilityAsOf=asof,eligibleCount=len(eligible),baselineReproduced=baseline_match,
        results=results,benchmark=benchmark(results[0]["start"],results[0]["end"]),
        limitations=["Same candidate filters, default all-tier ranking and EMA20 exit as original. Watch/independent can be purchased. Retrospective current eligibility and sector mapping, not point-in-time.",
          "All fills next-session adjusted close, fractional units, fixed costs, no tax, no liquidity modeling. Missing held bars use stale marks. Genuine open gaps shown only when available in existing cache.",
          "Portfolio variants fill vacant slots only; no daily rebalance. A uses original baseline exactly; B-E/G allocate target fraction of signal-date equity up to available cash. G max one holding per sector. Existing positions can drift. F buys top 1 with 100% Strong, 50% Selective, 0% Weak/Unknown, holds until EMA20 exit, no forced regime liquidation.",
          "Saved drawdown equity is exact from old log; price-level diagnostic uses present cache and can differ after adjustments. Trade overlap is not exact episode attribution; daily equity changes are exact.",
          "Exploratory same historical period, not independent validation. No claim of guaranteed drawdown limits."])
    write_json(OUT/"report.json",report)
    print("\nResults saved:",OUT/"report.json",flush=True)

if __name__=="__main__":main()
