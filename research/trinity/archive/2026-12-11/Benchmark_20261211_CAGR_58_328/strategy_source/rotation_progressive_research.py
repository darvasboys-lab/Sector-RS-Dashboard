"""Research only: G1 progressive position reduction and staged breadth recovery."""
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

OUT=Path("rotation_progressive_research")
MODES_G=[dict(name="G1_control",weight=1/3)]
for policy in ("EMA20_distance","entry_return"):
    for recovery in ("moderate","strong"):
        for rate in (0.,.06):
            MODES_G.append(dict(name=f"Prog_{policy}_{recovery}_cash{round(rate*100)}",
                weight=1/3,progressive=True,weakest=policy,recovery=recovery,cash_rate=rate))

def sim(c,e,h,l,o,choices,regimes,breadth,start,end,cost,cfg):
    days=c.loc[start:end].index
    cash=CAPITAL;pos={};pending=[];sell={};trades=[];curve=[]
    interest=0.;half=cost/2;missing=missed=delayed=0
    ref_peak=CAPITAL;cap=3;brakes=0;events=[];pause_days=0;recovery_days=0;stage_days={0:0,1:0,2:0,3:0};last_change=-1
    intraday=cfg.get("intraday",False)
    intraday_checked=intraday_missing=0;weak_days=0;weak_cash_days=0
    for i,t in enumerate(days):
        d=str(t.date());reg=regimes.get(d,"Unknown")
        if reg=="Weak":weak_days+=1
        if i:
            # Cash present at prior close earns the effective annual rate
            # until today's close, including non-trading calendar days.
            gain=cash*math.expm1(math.log1p(cfg.get("cash_rate",0))*(t-days[i-1]).days/365.2425)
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
        # Peak tracks active protection cycle, lifetime DD is reported
        # separately. A restoration resets the active reference to avoid
        # immediately re-triggering an already actioned drawdown.
        ref_peak=max(ref_peak,equity)
        dd=equity/ref_peak-1
        if cfg.get("progressive"):
            target=0 if dd<=-.10+1e-12 else 1 if dd<=-.07+1e-12 else 2 if dd<=-.05+1e-12 else 3
            if target<cap:
                old=cap;cap=target;last_change=i;recovery_days=0;brakes+=1
                events.append(dict(date=d,action="reduce",fromSlots=old,toSlots=cap,
                    equity=equity,referencePeak=ref_peak,cycleDrawdownPct=100*dd,
                    breadth=float(b) if np.isfinite(b) else None))
            # Count ordinary EMA20 exits toward reduction; then sell weakest
            # remaining holdings. Recheck after delayed fills.
            remaining=[s for s in pos if s not in sell]
            def weakness(s):
                p=pos[s];v=quote(s);em=float(e.at[t,s])
                a=v/em-1 if valid(v) and valid(em) else -float("inf")
                bret=v/p["entry"]-1 if valid(v) else -float("inf")
                return (a,bret,s) if cfg["weakest"]=="EMA20_distance" else (bret,a,s)
            extra=max(0,len(remaining)-cap)
            for s in sorted(remaining,key=weakness)[:extra]:
                sell[s]=(d,"Progressive portfolio SL")
            # No restore until reduction orders have filled; only one
            # slot restored per two new qualifying completed sessions.
            if cap<3:
                past=breadth.get(str(days[i-5].date()),float("nan")) if i>=5 else float("nan")
                # Moderate policy: first two slots at 45, final at 60.
                # Strong policy: all restorations require 60.
                threshold=60 if cfg["recovery"]=="strong" or cap==2 else 45
                good=(i>last_change and len(pos)<=cap and not sell
                    and np.isfinite(b) and np.isfinite(past) and b>=threshold and b-past>=3)
                recovery_days=recovery_days+1 if good else 0
                if recovery_days>=2:
                    old=cap;cap+=1;last_change=i;recovery_days=0
                    events.append(dict(date=d,action="restore",fromSlots=old,toSlots=cap,
                        equity=equity,referencePeak=ref_peak,cycleDrawdownPct=100*dd,
                        breadth=float(b)))
                    ref_peak=equity
            if cap<3:pause_days+=1
        stage_days[cap]+=1
        if reg=="Weak" and not pos:weak_cash_days+=1
        curve.append(dict(date=d,equity=equity,cash=cash,invested=invested,holding=";".join(sorted(pos)),exitPending=";".join(sorted(sell)),regime=reg,breadth=float(b) if np.isfinite(b) else None,paused=cap<3,allowedSlots=cap,referencePeak=ref_peak,cashInterestCumulative=interest))
        if i>=len(days)-2 or len(pos)>=cap:continue
        if cap<3 and reg in ("Weak","Unknown"):continue
        if cfg.get("weak") in ("pause","exit") and reg in ("Weak","Unknown"):continue
        w=cfg["weight"]
        if cfg.get("adaptive"):w*={"Strong":1.,"Selective":.5,"Weak":0.,"Unknown":0.}.get(reg,0.)
        if w<=0:continue
        remain=cash;sectors={p["sector"] for p in pos.values()};slots=cap-len(pos)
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
        cashInterestINR=interest,weakDays=weak_days,weakFullyCashDays=weak_cash_days,brakeEvents=brakes,portfolioStopEvents=events,pauseSessions=pause_days,stillPaused=cap<3,stageDays=stage_days,finalAllowedSlots=cap,
        exitCounts={reason:sum(r["exitReason"]==reason for r in trades) for reason in set(r["exitReason"] for r in trades)},
        winRatePct=float((pn>0).mean()*100) if len(pn) else None,
        profitFactor=float(gross_win/gross_loss) if gross_loss>0 else None,
        missingHeldBars=missing,missedEntryFills=missed,delayedExitBars=delayed,
        intradayChecked=intraday_checked,intradayMissing=intraday_missing,
        openPositions=list(pos),tradeLog=trades,curve=curve)

def tests():
    from rotation_g_research import sim as original
    dates=pd.bdate_range("2022-01-03",periods=16)
    c=pd.DataFrame({"A":[100,100,82,82,70,70,65,65]+[65]*8,
                    "B":[100,100,100,100,94,94,87,87]+[87]*8,
                    "C":[100,100,100,100,100,100,85,85]+[85]*8},index=dates,dtype=float)
    e=c*0+50
    start=str(dates[0].date());end=str(dates[-1].date())
    rows=[dict(symbol=s,sector=s,state="watch",priority=90) for s in c]
    choices={str(t.date()):rows for t in dates}
    breadth={str(t.date()):v for t,v in zip(dates,[60,60,35,30,31,32,33,34,45,49,52,55,60,64,68,70])}
    regimes={d:"Strong" if b>=60 else "Selective" if b>=45 else "Weak" for d,b in breadth.items()}
    a=sim(c,e,c+1,c-1,c,choices,regimes,breadth,start,end,.005,MODES_G[0])
    old=original(c,e,c+1,c-1,c,choices,regimes,start,end,.005,MODES_G[0])
    assert abs(a["finalCapital"]-old["finalCapital"])<1e-6
    x=sim(c,e,c+1,c-1,c,choices,regimes,breadth,start,end,0,MODES_G[1])
    reductions=[r for r in x["portfolioStopEvents"] if r["action"]=="reduce"]
    assert [r["toSlots"] for r in reductions]==[2,1,0]
    assert [r["symbol"] for r in x["tradeLog"] if r["exitReason"]=="Progressive portfolio SL"]==["A","B","C"]
    restores=[r for r in x["portfolioStopEvents"] if r["action"]=="restore"]
    assert [r["toSlots"] for r in restores]==[1,2,3]
    assert all(not r["holding"] for r in x["curve"][7:10])
    assert x["maxDrawdownPct"]<-10
    assert sum(x["stageDays"].values())==len(dates)
    y=sim(c,e,c+1,c-1,c,choices,regimes,breadth,start,end,0,MODES_G[2])
    assert y["cashInterestINR"]>0
    print("PASS: G parity, weakest-first progressive reductions, staged recovery, cash yield and lifetime DD.",flush=True)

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
            print("  Sessions at 0/1/2/3 allowed slots:",r["stageDays"],"| restorations",sum(x["action"]=="restore" for x in events),"| final slots",r["finalAllowedSlots"],flush=True)
    write_json(OUT/"report.json",dict(initialCapital=CAPITAL,eligibilityAsOf=asof,baselineReproduced=matched,results=results,limitations=[
        "Original G1 control unchanged: three distinct sectors, target 1/3 equity per new position, individual EMA20 exits, no daily rebalance.",
        "Progressive slot caps 2/1/0 at 5/7/10% active-cycle peak drawdown. Existing ordinary EMA exits count toward reductions; additional weakest positions sold at next available close. Multiple thresholds can be crossed together. No new entries in weak/unknown breadth while reduced; slot caps not guaranteed allocation limits.",
        "Weakest measured by distance from EMA20 or return since entry, separately tested. Restore one slot after two consecutive qualifying closes after reduction fills, breadth +3 vs five sessions earlier and >=45 for first two slots, >=60 for final (or >=60 for all in strong policy). Reset active peak on each restoration. Lifetime DD never resets.",
        "Cash return 0% or assumed 6% effective annual on all idle cash; no actual fund NAV, taxation or settlement delay. Daily close signals and next close fills, not immediate intraday. Losses can exceed triggers.",
        "Retrospective current eligible universe, existing adjusted cache and survivorship/legacy fill bias. No independent holdout."]))
    print("Results:",OUT/"report.json",flush=True)

if __name__=="__main__":main()
