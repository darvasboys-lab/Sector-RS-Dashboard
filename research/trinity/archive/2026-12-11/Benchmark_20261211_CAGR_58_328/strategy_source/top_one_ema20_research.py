"""Research only: exact dashboard top-ranked recommendation, all-in, EMA20 close exit.

Uses existing local adjusted HLC/OHLC, no network and no dashboard writes.
Run python top_one_ema20_research.py [--years 6] [--end YYYY-MM-DD].
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from datetime import datetime,timedelta
import numpy as np
import pandas as pd
from sector_catchup import build
from eligible_breadth import read_eligible
from recommendation_journal import macro_score,macro_snapshot,read_js,rotation_priority,IST
from smart_shortlist import freshness

CAPITAL=1_000_000.
OUT=Path("top_one_ema20_research")

def dashboard_rank(rows,macro,eligible):
    # Equivalent to default sector_catchup.js rank: all tiers, min RS 80,
    # min 2 movers (independent exempt), all patterns/sectors, min quality 0.
    def allowed(r):
        if r["symbol"] not in eligible or r["rs"]<80:return False
        state=r["state"]
        if state=="independent":return r["rs"]>=90 and not r.get("sectorConfirmed")
        if state=="emerging":return not r.get("sectorConfirmed") and r["moved"]>=2
        return state in ("ready","watch") and r.get("sectorConfirmed") is True and r["moved"]>=2
    def tier(r):
        return 0 if r["state"]=="ready" else 1 if r["state"]=="emerging" and r.get("earlyPlan") else 2 if r["state"]=="watch" else 3 if r["state"]=="emerging" else 4
    return sorted((r for r in rows if allowed(r)),key=lambda r:(tier(r),-rotation_priority(r,macro_score(r["sector"],macro)),-r["score"],-r["rs"],r["symbol"]))

def valid(v):return np.isfinite(v) and v>0

def simulate(close,ema,choices,start,end,cost):
    """Close signals, precommitted next-session close fills. Fractional
    adjusted-price units give exact 100% capital exposure. No leverage."""
    days=close.loc[start:end].index
    if len(days)<2:raise ValueError("Need at least two sessions")
    cash=CAPITAL;pos=None;pending=None;exit_pending=False
    trades=[];curve=[];missing=0;missed=0;delayed=0;invested=0
    for i,t in enumerate(days):
        d=t.strftime("%Y-%m-%d")
        def quote(s):return float(close.at[t,s]) if s in close.columns else float("nan")
        if exit_pending and pos:
            fill=quote(pos["symbol"])
            if valid(fill):
                cash=pos["units"]*fill*(1-cost/2)
                trades.append(dict(symbol=pos["symbol"],sector=pos["sector"],state=pos["state"],signal=pos["signal"],entryDate=pos["entryDate"],exitDate=d,exitSignal=pos["exitSignal"],entry=pos["entry"],exit=fill,priority=pos["priority"],heldSessions=i-pos["i"],netPct=100*(cash/pos["capital"]-1),pnl=cash-pos["capital"],exitReason="EMA20 close break"))
                pos=None;exit_pending=False
            else:delayed+=1
        if pending is not None and pos is None:
            fill=quote(pending["symbol"])
            if valid(fill):
                pos={**pending,"units":cash/(fill*(1+cost/2)),"capital":cash,"entry":fill,"entryDate":d,"i":i,"mark":fill}
                cash=0.
            else:missed+=1
            pending=None
        if pos:
            invested+=1
            v=quote(pos["symbol"])
            if valid(v):
                pos["mark"]=v
                e=float(ema.at[t,pos["symbol"]])
                if not valid(e):missing+=1
                elif not exit_pending and v<e:
                    pos["exitSignal"]=d;exit_pending=True
            else:missing+=1
        # New rank is evaluated after today's closing fills, not before.
        if pos is None and i<len(days)-2:
            candidate=choices.get(d)
            if candidate is not None:pending=dict(candidate,signal=d)
        mark=cash if pos is None else pos["units"]*pos["mark"]*(1-cost/2)
        curve.append(dict(date=d,equity=mark,holding=pos["symbol"] if pos else "",exitPending=exit_pending))
    # Final position is marked to its last observed close, net of assumed
    # sale costs, not falsely recorded as an executed EMA20 exit.
    values=np.array([CAPITAL]+[r["equity"] for r in curve])
    dd=values/np.maximum.accumulate(values)-1
    elapsed=(days[-1]-days[0]).days/365.2425
    pnl=np.array([r["pnl"] for r in trades],dtype=float)
    pct=np.array([r["netPct"] for r in trades],dtype=float)
    gains=pnl[pnl>0].sum();loss=-pnl[pnl<0].sum()
    annual={};prev=CAPITAL
    for year,g in pd.DataFrame(curve).groupby(lambda i:curve[i]["date"][:4],sort=True):
        last=float(g["equity"].iloc[-1]);annual[year]=100*(last/prev-1);prev=last
    return dict(start=days[0].strftime("%Y-%m-%d"),end=days[-1].strftime("%Y-%m-%d"),years=elapsed,
        costPct=cost*100,finalCapital=float(values[-1]),totalReturnPct=float((values[-1]/CAPITAL-1)*100),
        cagrPct=float(((values[-1]/CAPITAL)**(1/elapsed)-1)*100),maxDrawdownPct=float(dd.min()*100),
        completedTrades=len(trades),winRatePct=float((pnl>0).mean()*100) if len(pnl) else None,
        avgTradePct=float(pct.mean()) if len(pct) else None,profitFactor=float(gains/loss) if loss>0 else None,
        exposurePct=100*invested/len(days),worstTradePct=float(pct.min()) if len(pct) else None,
        bestTradePct=float(pct.max()) if len(pct) else None,missingHeldBars=missing,missedEntryFills=missed,
        delayedExitBars=delayed,openPosition=pos["symbol"] if pos else None,
        openPositionExitPending=exit_pending,annualReturnsPct=annual,tradeLog=trades,curve=curve)

def self_test():
    dates=pd.bdate_range("2022-01-03",periods=7)
    c=pd.DataFrame({"A":[100,110,120,105,90,91,92],"B":[100]*7},index=dates,dtype=float)
    e=pd.DataFrame({"A":[95,100,105,110,100,99,99],"B":[90]*7},index=dates,dtype=float)
    choices={dates[0].strftime("%Y-%m-%d"):dict(symbol="A",sector="X",state="watch",priority=90),
             dates[2].strftime("%Y-%m-%d"):dict(symbol="B",sector="Y",state="ready",priority=99)}
    x=simulate(c,e,choices,str(dates[0].date()),str(dates[-1].date()),0)
    assert x["completedTrades"]==1 and x["tradeLog"][0]["entry"]==110 and x["tradeLog"][0]["exit"]==90
    assert x["tradeLog"][0]["exitSignal"]==str(dates[3].date()) and x["openPosition"] is None
    assert abs(x["finalCapital"]-CAPITAL*90/110)<1e-6
    y=simulate(c,e,choices,str(dates[0].date()),str(dates[-1].date()),.005)
    assert abs(y["finalCapital"]-CAPITAL*90/110*(1-.0025)/(1+.0025))<1e-6
    row=dict(symbol="A",sector="X",state="watch",rs=95,sectorConfirmed=True,moved=3,peers=10,score=50,held20=20,health=60,sectorRS=70,stock5=3,sector5=2,sectorChecks={"median":2,"previousMedian":1},cleanRunner={"days":252,"held":220,"rate":3})
    other={**row,"symbol":"B","cleanRunner":{"days":252,"held":160,"rate":12}}
    assert dashboard_rank([other,row],{},{"A","B"})[0]["symbol"]=="A"
    assert dashboard_rank([row,{**other,"state":"ready"}],{},{"A","B"})[0]["symbol"]=="B"
    print("Self-tests passed: rank order, tier priority, next-close fills, no rotation while held, EMA20 exit, full compounding and costs.",flush=True)

def benchmark(start,end):
    path=Path("market_index_prices.pkl")
    if not path.exists():return None
    try:
        x=pd.read_pickle(path).get("nifty50")
        if not isinstance(x,pd.DataFrame):return None
        c=x["close"].sort_index().loc[start:end].dropna()
        if len(c)<2 or c.index[0].strftime("%Y-%m-%d")!=start or c.index[-1].strftime("%Y-%m-%d")!=end:return None
        years=(c.index[-1]-c.index[0]).days/365.2425
        return {"type":"Nifty 50 price index, dividends excluded","cagrPct":float(((c.iloc[-1]/c.iloc[0])**(1/years)-1)*100),"returnPct":float((c.iloc[-1]/c.iloc[0]-1)*100)}
    except Exception:return None

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--years",type=int,default=6)
    ap.add_argument("--end",default=None,help="Historical end date; never beyond available completed-session cache")
    ap.add_argument("--self-test",action="store_true")
    args=ap.parse_args()
    self_test()
    if args.self_test:return
    if args.years<1:raise ValueError("years must be positive")
    cache=pd.read_pickle("prices_hlc.pkl")
    close=cache["close"].sort_index()
    latest=close.index[-1].strftime("%Y-%m-%d")
    now=datetime.now(IST)
    quality,_=freshness(cache.get("refresh_meta"),latest,now)
    usable=close.index
    if not quality["verified"]:
        usable=usable[:-1]
        print("Latest cached session excluded because completed-session coverage is unverified:",quality["reason"],flush=True)
    # Also exclude today's unfinished candle irrespective of provider metadata.
    if (now.hour,now.minute)<(15,45):usable=usable[usable< pd.Timestamp(now.date())]
    else:usable=usable[usable<=pd.Timestamp(now.date())]
    if args.end:usable=usable[usable<=pd.Timestamp(args.end)]
    if not len(usable):raise ValueError("No usable historical sessions")
    end=usable[-1];start=end-pd.DateOffset(years=args.years)
    if close.index[0]>start-pd.Timedelta(days=400):raise ValueError("Requested period plus at least 400 calendar days of warmup is unavailable")
    mapping_df=pd.read_csv("sectors.csv")
    mapping=dict(zip(mapping_df.Symbol.str.strip().str.upper(),mapping_df.Sector.str.strip()))
    allowed,asof=read_eligible();eligible=set(allowed)
    sliced={k:v.loc[v.index<=end] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
    print("Reconstructing original V27.3 candidates with current rank2 weights, full history; no download.",flush=True)
    radar=build(sliced,mapping,eligible,asof,snapshot_limit=None)
    close=sliced["close"].sort_index()
    h=sliced["high"].reindex_like(close);l=sliced["low"].reindex_like(close)
    good=np.isfinite(close)&(close>0)&np.isfinite(h)&np.isfinite(l)&(h>=close)&(l<=close)&(l>0)
    close=close.where(good);ema=close.ewm(span=20,adjust=False,min_periods=20).mean()
    macro=read_js("macro_data.js","MACRO_DATA")
    choices={};macro_days=0;candidate_days=0;empty_days=0;tiers={}
    for t in close.loc[start:end].index:
        d=t.strftime("%Y-%m-%d")
        if d not in radar["dates"]:raise RuntimeError("Missing reconstructed session "+d)
        snap=radar["dates"][d];ms=macro_snapshot(d,macro)
        if ms:macro_days+=1
        rows=dashboard_rank(snap["rows"],ms,eligible)
        if rows:
            r=rows[0];candidate_days+=1;tiers[r["state"]]=tiers.get(r["state"],0)+1
            choices[d]=dict(symbol=r["symbol"],sector=r["sector"],state=r["state"],priority=rotation_priority(r,macro_score(r["sector"],ms)))
        else:empty_days+=1
    OUT.mkdir(exist_ok=True)
    results=[]
    pd.DataFrame([dict(date=d,**r) for d,r in choices.items()]).to_csv(OUT/"daily_top_rank.csv",index=False)
    for cost in (0,.005,.01):
        x=simulate(close,ema,choices,start,end,cost)
        tag={0:"gross",.005:"base",.01:"stress"}[cost]
        pd.DataFrame(x.pop("tradeLog")).to_csv(OUT/(tag+"_trades.csv"),index=False)
        pd.DataFrame(x.pop("curve")).to_csv(OUT/(tag+"_equity.csv"),index=False)
        results.append(x)
        print(f"Cost {x['costPct']:.2f}% | CAGR {x['cagrPct']:.2f}% | Total {x['totalReturnPct']:.2f}% | Final capital INR {x['finalCapital']:,.2f} | Max DD {x['maxDrawdownPct']:.2f}% | Trades {x['completedTrades']} | Exposure {x['exposurePct']:.2f}% | missing held bars {x['missingHeldBars']} | open position {x['openPosition']}",flush=True)
        print("Calendar-year returns:",{k:round(v,2) for k,v in x["annualReturnsPct"].items()},flush=True)
    bm=benchmark(results[1]["start"],results[1]["end"])
    report=dict(strategy="Current default all-tier rank2, one holding at a time, EMA20 daily close exit",initialCapital=CAPITAL,
        candidateDays=candidate_days,emptyDays=empty_days,topRankStates=tiers,macroAvailableDays=macro_days,
        eligibleCount=len(eligible),eligibilityAsOf=asof,latestCacheDate=latest,cacheQuality=quality,
        benchmark=bm,results=results,
        limitations=["Exploratory retrospective simulation: today's eligibility and sector mappings applied to historical dates; survivorship/selection bias.",
        "Adjusted price references, fractional units, all available capital invested; no leverage, tax or liquidity constraints. Fixed round-trip cost assumptions split equally between buy and sell.",
        "Signal at daily close; precommitted next-session close entry and exit. Buy top displayed candidate even if watch/independent or trigger not confirmed. Ignore other targets/stops. Hold through rank changes. Cash when no candidate.",
        "Existing macro and genuine open history can be incomplete; no historical inputs invented. Earlier cached observations may include legacy forward fills.",
        "Final open position marked net of estimated exit cost; missing held bars use last mark and make results uncertain. No guarantee of EMA20 execution price or future performance.",
        "Calendar-year first/last rows may be partial. Nifty benchmark only when identical start/end dates are locally available. No independent holdout."],
        codeHashes={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in ("sector_catchup.py","recommendation_journal.py","top_one_ema20_research.py")})
    tmp=OUT/"report.json.tmp";tmp.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf8");os.replace(tmp,OUT/"report.json")
    print("Candidate days:",candidate_days,"| empty:",empty_days,"| any macro history:",macro_days,"| eligibility:",asof,flush=True)
    print("Nifty benchmark:",bm if bm else "Matching full-period cache unavailable",flush=True)
    print("Report:",OUT/"report.json",flush=True)

if __name__=="__main__":main()
