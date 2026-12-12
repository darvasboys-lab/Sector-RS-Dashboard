"""Research only: original G1 with 5/7/10% portfolio SL and breadth recovery."""
import argparse
import json
from pathlib import Path
from datetime import datetime
import math
import numpy as np
import pandas as pd
from rotation_portfolio_research import (BASE,OUT as PREV,MODES,portfolio,audit,write_json)
from top_one_ema20_research import CAPITAL,dashboard_rank,valid,benchmark
from sector_catchup import build
from eligible_breadth import read_eligible
from recommendation_journal import macro_snapshot,macro_score,rotation_priority,read_js,IST
from smart_shortlist import freshness

OUT=Path("rotation_portfolio_stop_research")
MODES_G=[dict(name="G1_control",weight=1/3)]
for sl in (.05,.07,.10):
    for recovery in (45,60):
        for rate in (0.,.06):
            MODES_G.append(dict(name=f"P{round(sl*100)}_B{recovery}_cash{round(rate*100)}",
                weight=1/3,stop=sl,recovery=recovery,cash_rate=rate))

def sim(c,e,h,l,o,choices,regimes,breadth,start,end,cost,cfg):
    days=c.loc[start:end].index
    cash=CAPITAL;pos={};pending=[];sell={};trades=[];curve=[]
    interest=0.;half=cost/2;missing=missed=delayed=0
    ref_peak=CAPITAL;paused=False;brakes=0;events=[];pause_days=0;recovery_days=0
    intraday=cfg.get("intraday",False)
    intraday_checked=intraday_missing=0;weak_days=0;weak_cash_days=0
    for i,t in enumerate(days):
        d=str(t.date());reg=regimes.get(d,"Unknown")
        if reg=="Weak":weak_days+=1
        if i:
            # Cash present at prior close earns the effective annual rate
            # until today's close, including non-trading calendar days.
            gain=cash*math.expm1(math.log1p((cfg.get("cash_rate",0) if paused and not pos else 0))*(t-days[i-1]).days/365.2425)
            cash+=gain;interest+=gain
        def quote(s):return float(c.at[t,s])
        def exit_trade(s,v,signal,reason):
            nonlocal cash
            p=pos.pop(s);net=p["units"]*v*(1-half);cash+=net
            sell.pop(s,None)
            trades.append(dict(symbol=s,sector=p["sector"],state=p["state"],signal=p["signal"],entryDate=p["entryDate"],exitDate=d,exitSignal=signal,entry=p["entry"],exit=v,priority=p["priority"],heldSessions=i-p["i"],netPct=100*(net/p["paid"]-1),pnl=net-p["paid"],exitReason=reason))
        if intraday and i:
            # Prior completed EMA20 is fixed throughout today's session.
            # Gap through stop: genuine open; otherwise stop reference.
            # No fabricated opens. Variant must have complete held-day
            # coverage, otherwise its results are marked UNAVAILABLE.
            for s in list(pos):
                stop=float(e.at[days[i-1],s]);op=float(o.at[t,s]);lo=float(l.at[t,s]);hi=float(h.at[t,s])
                intraday_checked+=1
                if not all(valid(x) for x in (stop,op,lo,hi)) or not lo<=op<=hi:
                    intraday_missing+=1;continue
                if op<=stop or lo<=stop:
                    exit_trade(s,min(op,stop),str(days[i-1].date()),"Prior EMA20 intraday stop")
        for s,(signal,reason) in list(sell.items()):
            v=quote(s)
            if not valid(v):delayed+=1;continue
            exit_trade(s,v,signal,reason)
        for r in pending:
            s=r["symbol"];v=quote(s)
            if s in pos or len(pos)>=3 or not valid(v) or r["budget"]>cash+1e-7:
                missed+=1;continue
            budget=min(cash,r["budget"])
            if budget<=0:continue
            pos[s]={**r,"units":budget/(v*(1+half)),"paid":budget,"entry":v,"entryDate":d,"i":i,"mark":v}
            cash-=budget
        pending=[]
        for s,p in pos.items():
            v=quote(s)
            if not valid(v):missing+=1;continue
            p["mark"]=v;em=float(e.at[t,s])
            if not valid(em):missing+=1
            if s not in sell:
                if cfg.get("emergency") and v<=p["entry"]*(1-cfg["emergency"]):
                    sell[s]=(d,"Emergency close loss")
                elif valid(em) and v<em:
                    sell[s]=(d,"EMA20 close break")
        invested=sum(p["units"]*p["mark"]*(1-half) for p in pos.values())
        equity=cash+invested
        if cfg.get("weak")=="exit" and reg in ("Weak","Unknown"):
            for s in pos:sell.setdefault(s,(d,"Weak breadth exit"))
        b=breadth.get(d,float("nan"))
        if paused:
            pause_days+=1
            if not pos:
                event=events[-1]
                if event["liquidationDate"] is None:
                    event.update(liquidationDate=d,liquidationEquity=equity,
                        realizedCycleDrawdownPct=100*(equity/event["referencePeak"]-1))
                past=breadth.get(str(days[i-5].date()),float("nan")) if i>=5 else float("nan")
                good=(d>event["liquidationDate"] and np.isfinite(b) and np.isfinite(past)
                      and b>=cfg["recovery"] and b-past>=3)
                recovery_days=recovery_days+1 if good else 0
                if recovery_days>=2:
                    paused=False;ref_peak=equity
                    event.update(recoveryDate=d,recoveryBreadth=float(b),recoveryEquity=equity,
                        waitingSessions=i-event["triggerIndex"])
                    recovery_days=0
            else:
                for s in pos:sell[s]=(events[-1]["triggerDate"],"Portfolio SL")
        if not paused:
            ref_peak=max(ref_peak,equity)
            if cfg.get("stop") and pos and equity/ref_peak-1<=-cfg["stop"]+1e-12:
                paused=True;brakes+=1;recovery_days=0
                events.append(dict(triggerDate=d,triggerIndex=i,referencePeak=ref_peak,
                    triggerEquity=equity,triggerDrawdownPct=100*(equity/ref_peak-1),
                    triggerBreadth=float(b) if np.isfinite(b) else None,
                    liquidationDate=None,recoveryDate=None,holdings=sorted(pos)))
                for s in pos:sell[s]=(d,"Portfolio SL")
        if reg=="Weak" and not pos:weak_cash_days+=1
        curve.append(dict(date=d,equity=equity,cash=cash,invested=invested,holding=";".join(sorted(pos)),exitPending=";".join(sorted(sell)),regime=reg,breadth=float(b) if np.isfinite(b) else None,paused=paused,referencePeak=ref_peak,cashInterestCumulative=interest))
        if i>=len(days)-2 or len(pos)>=3 or paused:continue
        if cfg.get("weak") in ("pause","exit") and reg in ("Weak","Unknown"):continue
        w=cfg["weight"]
        if cfg.get("adaptive"):w*={"Strong":1.,"Selective":.5,"Weak":0.,"Unknown":0.}.get(reg,0.)
        if w<=0:continue
        remain=cash;sectors={p["sector"] for p in pos.values()};slots=3-len(pos)
        for r in choices.get(d,[]):
            if slots<=0 or remain<=1e-8:break
            if r["symbol"] in pos or r["sector"] in sectors:continue
            target=w
            if cfg.get("risk"):
                # Estimate position risk at signal close, not future fill.
                # Floor 1% distance prevents singular sizing; cap 1/3 NAV.
                v=quote(r["symbol"]);em=float(e.at[t,r["symbol"]])
                if not valid(v) or not valid(em) or v<=em:continue
                target=min(target,cfg["risk"]/max(.01,(v-em)/v))
            budget=min(target*equity,remain)
            pending.append({**r,"signal":d,"budget":budget})
            sectors.add(r["sector"]);slots-=1;remain-=budget
    vals=np.r_[CAPITAL,[r["equity"] for r in curve]]
    elapsed=(days[-1]-days[0]).days/365.2425
    annual={};prev=CAPITAL
    for yr,g in pd.DataFrame(curve).groupby(lambda i:curve[i]["date"][:4],sort=True):
        v=float(g["equity"].iloc[-1]);annual[yr]=100*(v/prev-1);prev=v
    pn=np.array([r["pnl"] for r in trades],dtype=float)
    gross_win=pn[pn>0].sum();gross_loss=-pn[pn<0].sum()
    # Recent-period return is separately calculated from the last
    # observed closing equity before 2024, without restarting holdings.
    pre=[r["equity"] for r in curve if r["date"]<"2024-01-01"]
    recent=100*(vals[-1]/pre[-1]-1) if pre else None
    return dict(name=cfg["name"],settings=cfg,start=str(days[0].date()),end=str(days[-1].date()),costPct=100*cost,
        status="UNAVAILABLE: incomplete held-session genuine OHLC" if intraday_missing else "OK",
        finalCapital=float(vals[-1]),cagrPct=float(((vals[-1]/CAPITAL)**(1/elapsed)-1)*100),
        maxDrawdownPct=float((vals/np.maximum.accumulate(vals)-1).min()*100),
        recent2024OnwardPct=recent,completedTrades=len(trades),annualReturnsPct=annual,
        avgCapitalInvestedPct=100*float(np.mean([r["invested"]/r["equity"] for r in curve])),
        cashInterestINR=interest,weakDays=weak_days,weakFullyCashDays=weak_cash_days,brakeEvents=brakes,portfolioStopEvents=events,pauseSessions=pause_days,stillPaused=paused,
        exitCounts={reason:sum(r["exitReason"]==reason for r in trades) for reason in set(r["exitReason"] for r in trades)},
        winRatePct=float((pn>0).mean()*100) if len(pn) else None,
        profitFactor=float(gross_win/gross_loss) if gross_loss>0 else None,
        missingHeldBars=missing,missedEntryFills=missed,delayedExitBars=delayed,
        intradayChecked=intraday_checked,intradayMissing=intraday_missing,
        openPositions=list(pos),tradeLog=trades,curve=curve)

def tests():
    from rotation_g_research import sim as original
    dates=pd.bdate_range("2022-01-03",periods=16)
    c=pd.DataFrame({s:[100,100,80,75]+[100]*12 for s in ("A","B","C")},index=dates,dtype=float)
    e=c*0+50
    start=str(dates[0].date());end=str(dates[-1].date())
    rows=[dict(symbol=s,sector=s,state="watch",priority=90) for s in c]
    choices={str(t.date()):rows for t in dates}
    breadth={str(t.date()):v for t,v in zip(dates,[60,60,35,30,31,32,33,45,49,50,55,60,65,66,67,68])}
    regimes={d:"Strong" if b>=60 else "Selective" if b>=45 else "Weak" for d,b in breadth.items()}
    a=sim(c,e,c+1,c-1,c,choices,regimes,breadth,start,end,.005,MODES_G[0])
    old=original(c,e,c+1,c-1,c,choices,regimes,start,end,.005,MODES_G[0])
    assert abs(a["finalCapital"]-old["finalCapital"])<1e-6
    x=sim(c,e,c+1,c-1,c,choices,regimes,breadth,start,end,0,MODES_G[1])
    ev=x["portfolioStopEvents"][0]
    assert ev["triggerDate"]==str(dates[2].date()) and ev["liquidationDate"]==str(dates[3].date())
    assert ev["recoveryDate"]==str(dates[8].date()) and x["brakeEvents"]==1
    assert ev["realizedCycleDrawdownPct"] < -5 and x["maxDrawdownPct"]<=-25+1e-9
    assert all(not r["holding"] for r in x["curve"][3:9])
    assert sum(t["exitReason"]=="Portfolio SL" for t in x["tradeLog"])==3
    y=sim(c,e,c+1,c-1,c,choices,regimes,breadth,start,end,0,MODES_G[2])
    assert y["cashInterestINR"]>0 and y["finalCapital"]>x["finalCapital"]
    z=sim(c,e,c+1,c-1,c,choices,regimes,breadth,start,end,0,MODES_G[3])
    assert z["portfolioStopEvents"][0]["recoveryDate"]==str(dates[12].date())
    print("PASS: original G parity, full liquidation, next-close overshoot, cash pause, breadth recovery, 6% interest, lifetime DD.",flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");args=p.parse_args()
    tests()
    if args.self_test:return
    OUT.mkdir(exist_ok=True)
    cache=pd.read_pickle("prices_hlc.pkl")
    if not (PREV/"report.json").exists():raise ValueError("Run rotation_portfolio_research.py first")
    prev=json.loads((PREV/"report.json").read_text(encoding="utf8"))
    g=next(r for r in prev["results"] if r["mode"]=="G_top3_distinct_sectors" and abs(r["costPct"]-.5)<1e-8)
    # Keep prior outputs untouched.
    start=pd.Timestamp(g["start"]);end=pd.Timestamp(g["end"])
    c=cache["close"].sort_index();latest=str(c.index[-1].date());now=datetime.now(IST)
    quality,_=freshness(cache.get("refresh_meta"),latest,now)
    usable=c.index if quality["verified"] else c.index[:-1]
    usable=usable[usable<pd.Timestamp(now.date())] if (now.hour,now.minute)<(15,45) else usable[usable<=pd.Timestamp(now.date())]
    if not len(usable) or end>usable[-1]:raise ValueError("Prior test end not verified in cache")
    if c.index[0]>start-pd.Timedelta(days=400):raise ValueError("Insufficient warmup")
    mapping=pd.read_csv("sectors.csv");mapping=dict(zip(mapping.Symbol.str.strip().str.upper(),mapping.Sector.str.strip()))
    allowed,asof=read_eligible();eligible=set(allowed)
    sliced={k:v.loc[v.index<=end] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
    print("Reconstructing original recommendation rankings once; no download.",flush=True)
    radar=build(sliced,mapping,eligible,asof,snapshot_limit=None)
    c=sliced["close"].sort_index();h=sliced["high"].reindex_like(c);l=sliced["low"].reindex_like(c)
    c=c.where(np.isfinite(c)&(c>0)&np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0))
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    ec=c[[s for s in c.columns if s in mapping and s in eligible]]
    emas=[ec.ewm(span=k,adjust=False,min_periods=k).mean() for k in (10,20,50,200)]
    v=ec.notna()&emas[-1].notna()
    bs=sum(((ec>em)&v).sum(axis=1) for em in emas)/(4*v.sum(axis=1).replace(0,np.nan))*100
    breadth={str(t.date()):float(x) for t,x in bs.items()}
    o=sliced.get("open");o=o.reindex_like(c) if isinstance(o,pd.DataFrame) else c*float("nan")
    macro=read_js("macro_data.js","MACRO_DATA");choices={};regimes={}
    for t in c.loc[start:end].index:
        d=str(t.date());snap=radar["dates"][d];ms=macro_snapshot(d,macro);regimes[d]=snap["regime"]
        x=breadth[d];expected="Unknown" if not np.isfinite(x) else "Strong" if x>=60 else "Selective" if x>=45 else "Weak"
        if expected!=regimes[d]:raise RuntimeError("Breadth parity mismatch "+d)
        choices[d]=[dict(symbol=r["symbol"],sector=r["sector"],state=r["state"],priority=rotation_priority(r,macro_score(r["sector"],ms))) for r in dashboard_rank(snap["rows"],ms,eligible)]
    # Full-period genuine open coverage for ranked universe, not fabricated
    # from closes. Intraday test only if every actually held bar is valid.
    results=[];matched=None
    for cost in (.005,.01):
        for cfg in MODES_G:
            r=sim(c,e,h,l,o,choices,regimes,breadth,start,end,cost,cfg)
            tag=cfg["name"]+("_base" if cost==.005 else "_stress")
            if cfg["name"]=="G1_control" and cost==.005:
                matched=abs(r["finalCapital"]-g["finalCapital"])<.01 and abs(r["maxDrawdownPct"]-g["maxDrawdownPct"])<1e-7
                print("Original G reproduction:", "PASS" if matched else "DIFFERENT; use same-run control only",flush=True)
            if r["status"]!="OK":
                print(tag,"UNAVAILABLE: missing genuine held-session opens",r["intradayMissing"],"/",r["intradayChecked"],flush=True)
                results.append({k:r[k] for k in ("name","settings","costPct","status","intradayChecked","intradayMissing")});continue
            pd.DataFrame(r.pop("tradeLog")).to_csv(OUT/(tag+"_trades.csv"),index=False)
            pd.DataFrame(r.pop("curve")).to_csv(OUT/(tag+"_equity.csv"),index=False)
            events=r["portfolioStopEvents"]
            pd.DataFrame(events).to_csv(OUT/(tag+"_stops.csv"),index=False)
            results.append(r)
            print(f"{cfg['name']:26s} cost {cost*100:.2f}% | CAGR {r['cagrPct']:7.2f}% | DD {r['maxDrawdownPct']:7.2f}% | INR {r['finalCapital']:12,.2f} | 2024+ {r['recent2024OnwardPct']:7.2f}% | trades {r['completedTrades']} | cash income INR {r['cashInterestINR']:,.2f} | capital invested {r['avgCapitalInvestedPct']:.1f}% | missing {r['missingHeldBars']}",flush=True)
            print("  Annual:",{y:round(v,2) for y,v in r["annualReturnsPct"].items()},"| portfolio stops",r["brakeEvents"],"| paused sessions",r["pauseSessions"],"| still paused",r["stillPaused"],flush=True)
            if events:
                realized=[x["realizedCycleDrawdownPct"] for x in events if "realizedCycleDrawdownPct" in x]
                print("  Worst cycle drawdown at liquidation:",round(min(realized),2) if realized else None,"| completed recoveries",sum(x["recoveryDate"] is not None for x in events),flush=True)
    write_json(OUT/"report.json",dict(initialCapital=CAPITAL,eligibilityAsOf=asof,baselineReproduced=matched,results=results,limitations=[
        "Original G1 unchanged: three distinct sectors, 1/3 target per new holding, individual EMA20 exit. No daily rebalance.",
        "Portfolio stop references the peak of each active cycle; resets after full liquidation and recovery. Lifetime max DD never resets.",
        "Daily close trigger and next available close liquidation; not instantaneous intraday. Overshoot and accumulated cycle losses possible.",
        "Recovery after complete liquidation: two successive closes with breadth >=45 or >=60 and +3 points vs five sessions prior; no fixed cooldown. Next-close entries.",
        "Cash earns assumed 6% effective annual yield only while fully liquidated and paused, or zero in paired controls. No tax or fund settlement modeled.",
        "Retrospective current eligible universe, adjusted cache, legacy fills and survivorship bias. No independent holdout."]))
    print("Results:",OUT/"report.json",flush=True)

if __name__=="__main__":main()
