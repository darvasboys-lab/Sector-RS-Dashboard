"""Research only: original G expanded to 3/4/5/6/8/10 distinct sectors. No downloads or dashboard changes."""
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

OUT=Path("rotation_sector_count_research")
MODES_G=[dict(name=f"S{n}_cash{round(rate*100)}",slots=n,weight=1/n,cash_rate=rate)
         for n in (3,4,5,6,8,10) for rate in (0.,.06)]

def sim(c,e,h,l,o,choices,regimes,start,end,cost,cfg):
    slots_max=cfg["slots"]
    days=c.loc[start:end].index
    cash=CAPITAL;pos={};pending=[];sell={};trades=[];curve=[]
    interest=0.;half=cost/2;missing=missed=delayed=0
    ref_peak=CAPITAL;cool_until=-1;braking=False;brakes=0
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
            if s in pos or len(pos)>=slots_max or any(p["sector"]==r["sector"] for p in pos.values()) or not valid(v) or r["budget"]>cash+1e-7:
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
        if cfg.get("brake"):
            # A 10% equity drawdown from the active reference peak triggers
            # next-close liquidation, then 20 complete sessions in cash.
            # Reset reference after cooldown; not a hard DD guarantee.
            if braking and not pos:
                braking=False;cool_until=i+20;ref_peak=equity
            if not braking and i>=cool_until:
                ref_peak=max(ref_peak,equity)
                if pos and equity/ref_peak-1<=-cfg["brake"]:
                    braking=True;brakes+=1
                    for s in pos:sell.setdefault(s,(d,"Portfolio DD brake"))
            elif not braking and i<cool_until:ref_peak=equity
        if reg=="Weak" and not pos:weak_cash_days+=1
        assert len(pos)<=slots_max and len({p["sector"] for p in pos.values()})==len(pos) and cash>=-1e-7
        curve.append(dict(holdingsCount=len(pos),date=d,equity=equity,cash=cash,invested=invested,holding=";".join(sorted(pos)),exitPending=";".join(sorted(sell)),regime=reg,cashInterestCumulative=interest))
        if i>=len(days)-2 or len(pos)>=slots_max or braking or i<cool_until:continue
        if cfg.get("weak") in ("pause","exit") and reg in ("Weak","Unknown"):continue
        w=cfg["weight"]
        if cfg.get("adaptive"):w*={"Strong":1.,"Selective":.5,"Weak":0.,"Unknown":0.}.get(reg,0.)
        if w<=0:continue
        remain=cash;sectors={p["sector"] for p in pos.values()};slots=slots_max-len(pos)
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
    recent_values=np.array(([pre[-1]] if pre else [CAPITAL])+[r["equity"] for r in curve if r["date"]>="2024-01-01"])
    recent_dd=float((recent_values/np.maximum.accumulate(recent_values)-1).min()*100)
    daily=vals[1:]/vals[:-1]-1
    peak=np.maximum.accumulate(vals);underwater=vals<peak-1e-7
    streak=longest=0
    for flag in underwater:
        streak=streak+1 if flag else 0;longest=max(longest,streak)
    return dict(name=cfg["name"],settings=cfg,start=str(days[0].date()),end=str(days[-1].date()),costPct=100*cost,
        status="UNAVAILABLE: incomplete held-session genuine OHLC" if intraday_missing else "OK",
        finalCapital=float(vals[-1]),cagrPct=float(((vals[-1]/CAPITAL)**(1/elapsed)-1)*100),
        maxDrawdownPct=float((vals/np.maximum.accumulate(vals)-1).min()*100),
        recent2024OnwardPct=recent,recent2024MaxDDPct=recent_dd,longestUnderwaterSessions=longest,
        annualizedDailyVolPct=float(np.std(daily,ddof=1)*np.sqrt(252)*100),completedTrades=len(trades),annualReturnsPct=annual,
        avgHoldings=float(np.mean([r["holdingsCount"] for r in curve])),
        fullSlotsPct=100*float(np.mean([r["holdingsCount"]==slots_max for r in curve])),
        avgCapitalInvestedPct=100*float(np.mean([r["invested"]/r["equity"] for r in curve])),
        cashInterestINR=interest,weakDays=weak_days,weakFullyCashDays=weak_cash_days,brakeEvents=brakes,
        exitCounts={reason:sum(r["exitReason"]==reason for r in trades) for reason in set(r["exitReason"] for r in trades)},
        winRatePct=float((pn>0).mean()*100) if len(pn) else None,
        profitFactor=float(gross_win/gross_loss) if gross_loss>0 else None,
        missingHeldBars=missing,missedEntryFills=missed,delayedExitBars=delayed,
        intradayChecked=intraday_checked,intradayMissing=intraday_missing,
        openPositions=list(pos),tradeLog=trades,curve=curve)

def tests():
    from rotation_g_research import sim as original
    dates=pd.bdate_range("2022-01-03",periods=9)
    c=pd.DataFrame({f"A{i}":[100,100,105,110,110,108,107,106,105] for i in range(12)},index=dates,dtype=float)
    e=c*0+90
    d=str(dates[0].date());end=str(dates[-1].date())
    rows=[dict(symbol=s,sector="X" if i<3 else f"X{i}",state="watch",priority=100-i) for i,s in enumerate(c)]
    choices={d:rows}
    for cost in (.005,.01):
        for rate in (0.,.06):
            cfg=dict(name="test",slots=3,weight=1/3,cash_rate=rate)
            a=sim(c,e,c+2,c-2,c,choices,{},d,end,cost,cfg)
            b=original(c,e,c+2,c-2,c,choices,{},d,end,cost,cfg)
            assert abs(a["finalCapital"]-b["finalCapital"])<1e-6
            assert a["openPositions"]==b["openPositions"]
    z=sim(c,e,c+2,c-2,c,choices,{},d,end,0,dict(name="ten",slots=10,weight=.1))
    assert len(z["openPositions"])==10 and z["openPositions"][0]=="A0" and "A1" not in z["openPositions"] and "A2" not in z["openPositions"]
    assert abs(z["finalCapital"]-CAPITAL*1.05)<1e-6
    assert all(r["cash"]>=-1e-7 for r in z["curve"])
    z=sim(c,e,c+2,c-2,c,{d:rows[:1]}, {},d,end,0,dict(name="ten",slots=10,weight=.1))
    assert len(z["openPositions"])==1 and abs(z["finalCapital"]-CAPITAL*1.005)<1e-6
    print("PASS: original G parity at both costs/yields, unique sectors, ten slots, cash for unfilled slots, no leverage.",flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");args=p.parse_args()
    tests()
    if args.self_test:return
    OUT.mkdir(exist_ok=True)
    cache=pd.read_pickle("prices_hlc.pkl")
    if not (PREV/"report.json").exists():raise ValueError("Run rotation_portfolio_research.py first")
    prev=json.loads((PREV/"report.json").read_text(encoding="utf8"))
    g=next(r for r in prev["results"] if r["mode"]=="G_top3_distinct_sectors" and abs(r["costPct"]-.5)<1e-8)
    # Prior results remain untouched.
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
    o=sliced.get("open");o=o.reindex_like(c) if isinstance(o,pd.DataFrame) else c*float("nan")
    macro=read_js("macro_data.js","MACRO_DATA");choices={};regimes={}
    for t in c.loc[start:end].index:
        d=str(t.date());snap=radar["dates"][d];ms=macro_snapshot(d,macro);regimes[d]=snap["regime"]
        choices[d]=[dict(symbol=r["symbol"],sector=r["sector"],state=r["state"],priority=rotation_priority(r,macro_score(r["sector"],ms))) for r in dashboard_rank(snap["rows"],ms,eligible)]
    # Full-period genuine open coverage for ranked universe, not fabricated
    # from closes. Intraday test only if every actually held bar is valid.
    results=[];matched=None
    for cost in (.005,.01):
        for cfg in MODES_G:
            r=sim(c,e,h,l,o,choices,regimes,start,end,cost,cfg)
            tag=cfg["name"]+("_base" if cost==.005 else "_stress")
            if cfg["name"]=="S3_cash0" and cost==.005:
                matched=abs(r["finalCapital"]-g["finalCapital"])<.01 and abs(r["maxDrawdownPct"]-g["maxDrawdownPct"])<1e-7
                print("Original G reproduction:", "PASS" if matched else "DIFFERENT; use same-run control only",flush=True)
            if r["status"]!="OK":
                print(tag,"UNAVAILABLE: missing genuine held-session opens",r["intradayMissing"],"/",r["intradayChecked"],flush=True)
                results.append({k:r[k] for k in ("name","settings","costPct","status","intradayChecked","intradayMissing")});continue
            pd.DataFrame(r.pop("tradeLog")).to_csv(OUT/(tag+"_trades.csv"),index=False)
            pd.DataFrame(r.pop("curve")).to_csv(OUT/(tag+"_equity.csv"),index=False)
            results.append(r)
            print(f"{cfg['name']:26s} cost {cost*100:.2f}% | CAGR {r['cagrPct']:7.2f}% | DD {r['maxDrawdownPct']:7.2f}% | INR {r['finalCapital']:12,.2f} | 2024+ {r['recent2024OnwardPct']:7.2f}% | trades {r['completedTrades']} | cash income INR {r['cashInterestINR']:,.2f} | capital invested {r['avgCapitalInvestedPct']:.1f}% | missing {r['missingHeldBars']}",flush=True)
            print("  Annual:",{y:round(v,2) for y,v in r["annualReturnsPct"].items()},"| avg holdings",round(r["avgHoldings"],2),"| full slots %",round(r["fullSlotsPct"],2),"| 2024+ DD",round(r["recent2024MaxDDPct"],2),"| longest underwater sessions",r["longestUnderwaterSessions"],flush=True)
    write_json(OUT/"report.json",dict(initialCapital=CAPITAL,eligibilityAsOf=asof,baselineReproduced=matched,results=results,
      limitations=["Original G ranking and EMA20 exit unchanged; 3/4/5/6/8/10 maximum positions, one per distinct sector. Target 1/N of signal-date equity per fresh position, capped by available cash. No rebalancing or leverage; unfilled slots stay in cash; retained positions may drift.",
        "Daily signals execute next session close, adjusted-price fractional units; fixed round-trip costs, no liquidity model or tax.",
        "0% or assumed 6% effective annual rate on idle cash over calendar days, not actual fund NAV; no redemption delays or fund volatility.",
        "Retrospective current eligibility/sector mapping, legacy forward fills and survivorship bias; same explored period, no independent holdout. 2024+ is a descriptive subperiod not holdout."]))
    print("\nSUMMARY (only same-run comparisons)",flush=True)
    for cost in (.5,1.):
        print("Round-trip cost",cost,"%",flush=True)
        for r in sorted((x for x in results if x["costPct"]==cost and x["status"]=="OK"),key=lambda x:-x["cagrPct"]):
            print(f"{r['name']:14s} CAGR {r['cagrPct']:7.2f}% | DD {r['maxDrawdownPct']:7.2f}% | 2024+ {r['recent2024OnwardPct']:7.2f}% | avg holdings {r['avgHoldings']:4.2f} | CAGR/DD {r['cagrPct']/abs(r['maxDrawdownPct']) if r['maxDrawdownPct'] else float('nan'):5.2f}",flush=True)
    print("Results:",OUT/"report.json",flush=True)

if __name__=="__main__":main()
