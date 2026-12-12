"""Six-year, chronological strategy discovery; standalone, no network.
Run: python six_year_research.py
All fills are next-session adjusted-close REFERENCES, not executable historical quotes.
"""
import argparse
import json
import math
import os
from pathlib import Path
import numpy as np
import pandas as pd
from eligible_breadth import read_eligible

START="2020-12-08"
END="2026-12-08"
PERIODS=[("Development",START,"2022-12-31"),("Validation","2023-01-01","2024-12-31"),("Holdout","2025-01-01",END)]
CAPITAL=1_000_000
MAX_POS=10
RISK=.005
ALLOCATION=.10
HOLD=40
OUT=Path("six_year_research")
# Fixed, small candidate set before seeing the results.
FAMILIES=("EMA10 pullback","Tight consolidation","20 EMA shakeout","Strong-sector pullback")
EXITS=("2R","3R","EMA20 trail")

def features(cache,mapping,eligible):
    c=cache["close"].sort_index()
    if not c.index.is_unique or not c.columns.is_unique:raise ValueError("Duplicate price dates/symbols")
    c=c.loc[c.index<=pd.Timestamp(END),c.columns.intersection(list(mapping))].where(lambda x:np.isfinite(x)&(x>0))
    h=cache["high"].reindex_like(c);l=cache["low"].reindex_like(c)
    valid=np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0)
    c=c.where(valid);h=h.where(valid);l=l.where(valid)
    if c.index.min()>pd.Timestamp(START)-pd.Timedelta(days=400) or c.index.max()<pd.Timestamp("2026-12-01"):
        raise ValueError("Need approximately six years through December 2026 plus 400 calendar days of warmup. Check local price cache.")
    rs=sum(w*c.pct_change(k,fill_method=None) for k,w in ((63,.4),(126,.2),(189,.2),(252,.2))).rank(axis=1,pct=True)*100
    names=[s for s in c.columns if s in eligible]
    if not names:raise ValueError("No eligible cached symbols")
    c,h,l,rs=[x[names] for x in (c,h,l,rs)]
    e10,e20,e50,e200=[c.ewm(span=k,adjust=False,min_periods=k).mean() for k in (10,20,50,200)]
    high52=h.rolling(252,min_periods=252).max()
    d10=c/e10-1;d20=c/e20-1
    above=c.notna()&(c>=e20)
    hold20=above.rolling(20,min_periods=20).sum()
    hold10=(c>=e10).rolling(20,min_periods=20).sum()
    complete=c.notna().rolling(20,min_periods=20).sum().eq(20)
    trend=(rs>=80)&(c>=.90*high52)&(c>=e20)&(e10>e20)&(e20>=e20.shift(5))&(e50>e200)&(c>=50)&complete
    # Only observed, positive price series. No current bar is used before its close.
    base=trend&(hold20==20)&(hold10>=17)&(d10>=0)&(d10<=.025)&(d20<=.06)
    pull=base&(l<=e10*1.01)&(d10<=.015)&(c>=l+(h-l)*.5)
    tight=base&(h.rolling(3).max()/l.rolling(3).min()-1<=.035)&(c>=c.shift(1))
    shake=trend&(hold20==19)&(c.shift(1)<e20.shift(1))&(c.shift(2)>=e20.shift(2))&(d10>=0)&(d10<=.025)&(d20<=.06)&(c>c.shift(1))
    r5=c.pct_change(5,fill_method=None)*100
    valid_peer=r5.notna()&e20.notna()&c.notna()
    moved=valid_peer&(r5>=3)&(c>e20)
    healthy=valid_peer&(c>e20)
    strong=pd.DataFrame(False,index=c.index,columns=names)
    for sec in sorted(set(mapping[s] for s in names)):
        members=[s for s in names if mapping[s]==sec]
        if len(members)<4:continue
        v=valid_peer[members]
        ct=v.sum(axis=1).to_numpy()[:,None]-v.to_numpy(dtype=int)
        mv=moved[members].sum(axis=1).to_numpy()[:,None]-moved[members].to_numpy(dtype=int)
        hl=healthy[members].sum(axis=1).to_numpy()[:,None]-healthy[members].to_numpy(dtype=int)
        a=r5[members].where(v).to_numpy(dtype=float)
        # Positive median excluding candidate; equivalently strictly over half
        # positive is a conservative sufficient condition for positive median.
        pos=(a>0)
        pc=pos.sum(axis=1)[:,None]-pos.astype(int)
        ok=(ct>=max(3,math.ceil(.6*(len(members)-1))))&(mv>=2)&(mv>=.30*ct)&(hl>=.60*ct)&(pc>.5*ct)
        strong.loc[:,members]=ok
    # Same simple market health rule for all candidates. Current eligible
    # universe is not point-in-time; report this limitation prominently.
    valid_market=c.notna()&e200.notna()
    breadth=sum(((c>x)&valid_market).sum(axis=1) for x in (e10,e20,e50,e200))/(4*valid_market.sum(axis=1).replace(0,np.nan))*100
    market=breadth>=45
    # Stop determined on signal day. All exits trigger at close and execute
    # at next close, so gap losses may exceed original risk.
    support=pd.DataFrame(np.minimum(l.rolling(3).min(),e10),index=c.index,columns=names)*.998
    shake_support=pd.DataFrame(np.minimum(l.rolling(2).min(),e20),index=c.index,columns=names)*.998
    masks=[];stops=[]
    for sig,stop in zip((pull,tight,shake,pull&strong),(support,support,shake_support,support)):
        risk=(c-stop)/c
        sig=(sig&risk.ge(.005)&risk.le(.03)).mul(market,axis=0).fillna(False)
        masks.append(sig.to_numpy(dtype=bool));stops.append(stop.to_numpy(dtype=float))
    # Ranking is decided at signal close, not future execution or outcome.
    held=above.rolling(126,min_periods=100).mean()*100
    priority=(.75*rs+.25*held).to_numpy(dtype=float)
    return dict(dates=c.index,names=names,close=c.to_numpy(dtype=float),ema=e20.to_numpy(dtype=float),
                masks=masks,stops=stops,priority=priority,breadth=breadth)

def run(data,family,exit_kind,start,end,cost=.005):
    """Long-only, cash-limited chronological next-close reference portfolio."""
    dates=data["dates"];px=data["close"];ema=data["ema"];names=data["names"]
    mask=data["masks"][family];stops=data["stops"][family];rank=data["priority"]
    days=np.flatnonzero((dates>=pd.Timestamp(start))&(dates<=pd.Timestamp(end)))
    if len(days)<2:raise ValueError("Insufficient dates in "+start+" to "+end)
    cash=float(CAPITAL);positions={};orders=[];sell={};trades=[];curve=[];missing=0;unfilled=0;side=cost/2
    first,last=int(days[0]),int(days[-1])
    def valid(v):return np.isfinite(v) and v>0
    def exit_pos(j,t,reason):
        nonlocal cash
        p=positions.pop(j);v=float(px[t,j]);proceeds=p["qty"]*v*(1-side);cash+=proceeds
        pnl=proceeds-p["paid"];rr=pnl/p["plannedRisk"]
        trades.append(dict(symbol=names[j],signal=str(dates[p["signal"]].date()),entryDate=str(dates[p["t"]].date()),exitDate=str(dates[t].date()),entry=round(p["entry"],4),exit=round(v,4),qty=p["qty"],pnl=round(pnl,2),r=round(rr,6),pct=round(100*pnl/p["paid"],6),reason=reason))
    for t in days:
        t=int(t)
        # Orders generated only at previous close. Exits first, then buys.
        for j,reason in list(sell.items()):
            if j not in positions:sell.pop(j,None);continue
            if valid(px[t,j]):exit_pos(j,t,reason);sell.pop(j,None)
        for j,qty,stop,signal,planned_risk in orders:
            if j in positions or len(positions)>=MAX_POS or not valid(px[t,j]):
                unfilled+=1;continue
            fill=float(px[t,j]);paid=qty*fill*(1+side)
            if paid>cash:unfilled+=1;continue
            cash-=paid
            # Target computed from actual entry and PRECOMMITTED stop.
            # A gap below stop still counts as a fill; exit next close.
            unit=max(fill-stop,0)
            target=fill+int(exit_kind[0])*unit if exit_kind!="EMA20 trail" else math.inf
            positions[j]=dict(qty=qty,paid=paid,entry=fill,t=t,signal=signal,stop=stop,target=target,mark=fill,plannedRisk=planned_risk)
        orders=[]
        for j,p in list(positions.items()):
            v=px[t,j]
            if not valid(v):missing+=1;continue
            p["mark"]=float(v)
            if t==last:exit_pos(j,t,"Scheduled period end");sell.pop(j,None);continue
            if j in sell:continue
            # All styles respect EMA20, structural stop and 40-session timeout.
            reason=("Structural stop" if v<=p["stop"] else "EMA20 close exit" if valid(ema[t,j]) and v<ema[t,j] else "Target" if v>=p["target"] else "Time exit" if t-p["t"]>=HOLD else None)
            if reason:sell[j]=reason
        equity=cash+sum(p["qty"]*p["mark"] for p in positions.values())
        curve.append((str(dates[t].date()),equity))
        if t>=last-1:continue
        slots=MAX_POS-len(positions) # conservative: don't assume pending exits fill
        if slots<=0:continue
        candidates=np.flatnonzero(mask[t])
        candidates=sorted(candidates,key=lambda j:(-np.nan_to_num(rank[t,j],nan=-1),names[j]))
        budget=cash
        for j in candidates:
            if slots<=0:break
            if j in positions or not valid(px[t,j]):continue
            signal=float(px[t,j]);stop=float(stops[t,j]);risk=signal-stop
            if not np.isfinite(risk) or risk<=0:continue
            qty=int(min(equity*RISK/risk,equity*ALLOCATION/signal,budget/(signal*1.10)))
            if qty<=0:continue
            orders.append((int(j),qty,stop,t,qty*risk))
            budget-=qty*signal*1.10;slots-=1
    vals=np.array([CAPITAL]+[v for _,v in curve])
    dd=float(np.min(vals/np.maximum.accumulate(vals)-1)*100)
    rr=np.array([x["r"] for x in trades],dtype=float);wins=rr[rr>0];loss=rr[rr<0]
    profit=sum(max(0,x["pnl"]) for x in trades);loss_money=-sum(min(0,x["pnl"]) for x in trades)
    years=max((dates[last]-dates[first]).days/365.25,1/365.25)
    net=float(vals[-1]/CAPITAL-1)
    return dict(trades=len(trades),netPct=net*100,cagr=((1+net)**(1/years)-1)*100,
                maxDD=dd,winPct=float((rr>0).mean()*100) if len(rr) else None,
                avgR=float(rr.mean()) if len(rr) else None,
                payoff=float(wins.mean()/-loss.mean()) if len(wins) and len(loss) else None,
                pf=profit/loss_money if loss_money>0 else None,
                missingHeldBars=missing,unfilled=unfilled,unresolved=len(positions),
                curve=curve,tradeLog=trades,first=curve[0][0],last=curve[-1][0])

def metrics(x):
    return {k:v for k,v in x.items() if k not in ("curve","tradeLog")}
def qualifies(r,min_trades=30):
    return (r["trades"]>=min_trades and r["netPct"]>0 and r["avgR"] is not None and r["avgR"]>0
            and r["pf"] is not None and r["pf"]>=1.25 and r["payoff"] is not None and r["payoff"]>=1.5
            and r["maxDD"]>=-20 and r["unresolved"]==0 and r["missingHeldBars"]==0)
def label(f,e):return FAMILIES[f]+" / "+e
def fmt(v):return "—" if v is None else f"{v:.2f}"
def print_result(name,x):
    print(f"{name}: trades={x['trades']} net={fmt(x['netPct'])}% CAGR={fmt(x['cagr'])}% DD={fmt(x['maxDD'])}% PF={fmt(x['pf'])} payoff={fmt(x['payoff'])} avgR={fmt(x['avgR'])} win={fmt(x['winPct'])}% gaps={x['missingHeldBars']} unclosed={x['unresolved']}",flush=True)
def discover(data,asof):
    OUT.mkdir(exist_ok=True)
    # Candidates are screened only on development. Among those that pass,
    # select the best validation CAGR/drawdown tradeoff, before opening holdout.
    results=[];passed=[]
    for f in range(len(FAMILIES)):
        for e in EXITS:
            name=label(f,e)
            a=run(data,f,e,*PERIODS[0][1:])
            print_result("DEV "+name,a)
            v=run(data,f,e,*PERIODS[1][1:]) if qualifies(a) else None
            if v is not None:print_result("VAL "+name,v)
            results.append(dict(family=FAMILIES[f],exit=e,development=metrics(a),validation=metrics(v) if v is not None else None))
            if v is not None and qualifies(v):
                passed.append((v["cagr"]/max(5,abs(v["maxDD"])),f,e,a,v))
    report=dict(start=START,end=str(data["dates"][-1].date()),universe=len(data["names"]),eligibilityAsOf=asof,periods=PERIODS,
        costPct=.5,capital=CAPITAL,maxPositions=MAX_POS,riskPerSignalPct=.5,maxAllocationPct=10,
        limitations=["Current eligible universe, not historical constituents or market caps; survivorship/selection bias.",
        "Adjusted cached daily bars may include legacy forward fills; no liquidity or historical circuit checks.",
        "Close-reference next-session execution, not guaranteed fills; costs modeled but not actual brokerage.",
        "Final holdout not used for candidate selection in this run; not a guarantee or truly unseen historical data.",
        "Separate capital resets and scheduled end liquidation for each period; not one uninterrupted live equity curve."],candidates=results,winner=None)
    if passed:
        passed.sort(key=lambda x:(-x[0],x[1],x[2]))
        _,f,e,a,v=passed[0]
        print("\nLOCKED CANDIDATE BEFORE HOLDOUT:",label(f,e),flush=True)
        z=run(data,f,e,*PERIODS[2][1:])
        stress=run(data,f,e,*PERIODS[2][1:],cost=.01)
        print_result("HOLDOUT",z);print_result("HOLDOUT COST STRESS 1%",stress)
        verdict=qualifies(z) and stress["netPct"]>0 and stress["avgR"] is not None and stress["avgR"]>0 and stress["unresolved"]==0 and stress["missingHeldBars"]==0
        stitched=(math.prod(1+x["netPct"]/100 for x in (a,v,z))-1)*100
        report["winner"]=dict(strategy=label(f,e),passed=bool(verdict),development=metrics(a),validation=metrics(v),holdout=metrics(z),costStress=metrics(stress),stitchedPct=stitched)
        for period,res in zip(("development","validation","holdout"),(a,v,z)):
            pd.DataFrame(res["tradeLog"]).to_csv(OUT/(period+"_trades.csv"),index=False)
            pd.DataFrame(res["curve"],columns=["date","equity"]).to_csv(OUT/(period+"_equity.csv"),index=False)
        print("RESULT:", "Passed predeclared historical criteria (exploratory)" if verdict else "FAILED final holdout; do not promote",flush=True)
        print("Stitched six-year return (selected retrospectively, not OOS):",fmt(stitched)+"%",flush=True)
    else:print("\nRESULT: No strategy met development AND validation criteria. No winner invented.",flush=True)
    tmp=OUT/"report.json.tmp"
    tmp.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf8");os.replace(tmp,OUT/"report.json")
    print("Report:",OUT/"report.json",flush=True)
    return report

def self_test():
    dates=pd.bdate_range("2021-01-01",periods=8)
    # One buy at next close 101 after signal 100, target 2R = 107,
    # close at 108 triggers, exit next close 109. No same-bar cheating.
    close=np.array([100,101,104,108,109,110,110,110],dtype=float)[:,None]
    mask=np.zeros_like(close,dtype=bool);mask[0]=True
    data=dict(dates=dates,names=["TEST"],close=close,ema=np.full_like(close,95),masks=[mask],stops=[np.full_like(close,98)],priority=np.full_like(close,90))
    r=run(data,0,"2R",str(dates[0].date()),str(dates[-1].date()),cost=0)
    assert r["trades"]==1 and r["tradeLog"][0]["entry"]==101 and r["tradeLog"][0]["exit"]==109
    assert r["tradeLog"][0]["qty"]==1000 and r["netPct"]>0
    # Gap below stop is still a real model loss, not filtered retrospectively.
    data["close"]=np.array([100,96,94,94,94,94,94,94],dtype=float)[:,None]
    r=run(data,0,"2R",str(dates[0].date()),str(dates[-1].date()),cost=.005)
    assert r["trades"]==1 and r["tradeLog"][0]["entry"]==96 and r["tradeLog"][0]["exit"]==94 and r["netPct"]<0
    assert not qualifies(r)
    print("Synthetic execution, gap loss and selection rejection tests passed.",flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--self-test",action="store_true");args=parser.parse_args()
    self_test()
    if not args.self_test:
        cache=pd.read_pickle("prices_hlc.pkl")
        mapping=pd.read_csv("sectors.csv")
        sectors=dict(zip(mapping["Symbol"].str.strip().str.upper(),mapping["Sector"].str.strip()))
        eligible,asof=read_eligible()
        print("Preparing six-year research from local cache (no downloads)...",flush=True)
        discover(features(cache,sectors,set(eligible)),asof)
