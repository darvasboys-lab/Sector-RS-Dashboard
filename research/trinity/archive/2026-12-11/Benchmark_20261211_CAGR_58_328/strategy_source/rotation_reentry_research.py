"""Research only: buffered EMA20 stop + next-session SL candle high re-entry.
No dashboard changes. Daily OHLC cannot establish same-day event sequence.
"""
import argparse,json,math
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
from rotation_g_research import sim as control, OUT as PREV
from rotation_portfolio_research import write_json
from top_one_ema20_research import CAPITAL,dashboard_rank,valid
from sector_catchup import build
from eligible_breadth import read_eligible
from recommendation_journal import macro_snapshot,macro_score,rotation_priority,read_js,IST
from smart_shortlist import freshness

OUT=Path("rotation_reentry_research")
BASES=[
    dict(name="G1",weight=1/3),
    dict(name="L6",weight=1/3,adaptive=True,cash_rate=.06),
    dict(name="L6_60pct",weight=.20,adaptive=True,cash_rate=.06),
]

def run(c,e,h,l,o,choices,regimes,start,end,cost,cfg,fill_mode,reentry):
    """Stops use prior daily EMA20 * .99, frozen for each session.
    'adverse_HLC' uses day's low for stop and high for breakout as an
    adverse price-reference sensitivity, not reconstructed execution.
    'OHLC' uses actual open on gaps and stop/trigger otherwise; if any
    required bar is missing, the entire result is unavailable.
    Next-day breakout only; high of stop day is known at its close.
    If a re-entry day's low also touches the stop, assume stop after buy.
    """
    days=c.loc[start:end].index
    cash=CAPITAL;pos={};pending=[];reserve={};trades=[];curve=[]
    interest=0.;half=cost/2;checked=missing=ambiguous=0
    stopped=attempted=reentered=expired=blocked=missed=0
    for i,t in enumerate(days):
        d=str(t.date());reg=regimes.get(d,"Unknown")
        prev_reg=regimes.get(str(days[i-1].date()),"Unknown") if i else "Unknown"
        if i:
            gain=cash*math.expm1(math.log1p(cfg.get("cash_rate",0))*(t-days[i-1]).days/365.2425)
            cash+=gain;interest+=gain
        def quote(s):return float(c.at[t,s])
        def bar(s):
            nonlocal checked,missing
            checked+=1
            hi=float(h.at[t,s]);lo=float(l.at[t,s]);cl=quote(s)
            op=float(o.at[t,s]);stop=.99*float(e.at[days[i-1],s])
            ok=all(valid(v) for v in (hi,lo,cl,stop)) and lo<=cl<=hi
            if fill_mode=="OHLC":ok=ok and valid(op) and lo<=op<=hi
            if not ok:
                missing+=1
                return None
            return hi,lo,cl,op,stop
        next_reserve={}
        def stop_trade(s,fill,hi,reason):
            nonlocal cash,stopped
            p=pos.pop(s);net=p["units"]*fill*(1-half);cash+=net;stopped+=1
            trades.append(dict(symbol=s,sector=p["sector"],state=p["state"],entryDate=p["entryDate"],exitDate=d,
                signal=p["signal"],entry=p["entry"],exit=fill,netPct=100*(net/p["paid"]-1),
                pnl=net-p["paid"],exitReason=reason,reentry=p["reentry"],SLcandleHigh=hi))
            if reentry:
                next_reserve[s]=dict(symbol=s,sector=p["sector"],state=p["state"],priority=p["priority"],
                    trigger=hi,budget=net,stopDate=d)
        def buy(r,budget,fill,again):
            nonlocal cash
            if budget<=0 or budget>cash+1e-7 or not valid(fill):return False
            budget=min(budget,cash);cash-=budget
            pos[r["symbol"]]={**r,"paid":budget,"entry":fill,"entryDate":d,"units":budget/(fill*(1+half)),
                "mark":fill,"reentry":again}
            return True
        # Positions from prior sessions only. Entry at close is not
        # exposed to that day's earlier high/low.
        if i:
            for s in list(pos):
                b=bar(s)
                if b is None:continue
                hi,lo,cl,op,stop=b
                if lo<=stop:
                    fill=lo if fill_mode=="adverse_HLC" else min(op,stop)
                    stop_trade(s,fill,hi,"EMA20 minus 1%")
                else:pos[s]["mark"]=cl
        # Only prior day's reserved stop exits may re-enter today.
        # Prior known breadth gates re-entry; no today's close knowledge.
        for s,r in reserve.items():
            attempted+=1
            if cfg.get("adaptive") and prev_reg in ("Weak","Unknown"):
                blocked+=1;continue
            if s in pos or len(pos)>=3 or any(p["sector"]==r["sector"] for p in pos.values()):
                blocked+=1;continue
            b=bar(s)
            if b is None:continue
            hi,lo,cl,op,stop=b
            if hi<=r["trigger"]:
                expired+=1;continue
            fill=hi if fill_mode=="adverse_HLC" else max(op,r["trigger"])
            if not buy({**r,"signal":r["stopDate"]},min(r["budget"],cash),fill,True):
                blocked+=1;continue
            reentered+=1
            if lo<=stop:
                # Daily OHLC does not establish whether low preceded the
                # breakout. Conservative ordering: assume stop after entry.
                ambiguous+=1
                stop_trade(s,lo if fill_mode=="adverse_HLC" else min(fill,stop),hi,
                    "Re-entry day ambiguous; adverse stop ordering")
            else:pos[s]["mark"]=cl
        reserve=next_reserve
        # Previously scheduled fresh close entries have separate reserved
        # cash. Do not use uncommitted intraday proceeds to size orders.
        for r in pending:
            s=r["symbol"];fill=quote(s)
            if s in pos or len(pos)+len(reserve)>=3 or any(p["sector"]==r["sector"] for p in pos.values()) or any(p["sector"]==r["sector"] for p in reserve.values()):
                missed+=1;continue
            if not buy(r,min(r["budget"],max(0,cash-sum(x["budget"] for x in reserve.values()))),fill,False):missed+=1
        pending=[]
        for s,p in pos.items():
            v=quote(s)
            if valid(v):p["mark"]=v
        invested=sum(p["units"]*p["mark"]*(1-half) for p in pos.values())
        equity=cash+invested
        curve.append(dict(date=d,equity=equity,cash=cash,invested=invested,holding=";".join(sorted(pos)),regime=reg,
            reserved=";".join(sorted(reserve)),cashInterestCumulative=interest))
        if i>=len(days)-2:continue
        # Reserve one vacant slot and its stop proceeds for exactly one
        # session. If no breakout, release at next close. No new same-stock
        # entry may bypass the reserved trigger during that session.
        if cfg.get("adaptive") and reg in ("Weak","Unknown"):
            blocked+=len(reserve);reserve={};continue
        w=cfg["weight"]*({"Strong":1.,"Selective":.5}.get(reg,0.) if cfg.get("adaptive") else 1.)
        remain=max(0,cash-sum(r["budget"] for r in reserve.values()))
        sectors={p["sector"] for p in pos.values()}|{r["sector"] for r in reserve.values()}
        slots=3-len(pos)-len(reserve)
        for r in choices.get(d,[]):
            if slots<=0 or remain<=1e-8 or w<=0:break
            if r["symbol"] in pos or r["symbol"] in reserve or r["sector"] in sectors:continue
            budget=min(w*equity,remain)
            pending.append({**r,"signal":d,"budget":budget})
            remain-=budget;slots-=1;sectors.add(r["sector"])
    vals=np.r_[CAPITAL,[r["equity"] for r in curve]]
    elapsed=(days[-1]-days[0]).days/365.2425
    pre=[r["equity"] for r in curve if r["date"]<"2024-01-01"]
    pnl=[r["pnl"] for r in trades if r["reentry"]]
    return dict(status="UNAVAILABLE: incomplete required price bars" if missing else "OK",
        finalCapital=float(vals[-1]),cagrPct=float(((vals[-1]/CAPITAL)**(1/elapsed)-1)*100),
        maxDrawdownPct=float((vals/np.maximum.accumulate(vals)-1).min()*100),
        recent2024OnwardPct=100*(vals[-1]/pre[-1]-1) if pre else None,
        completedTrades=len(trades),stops=stopped,reentryAttempts=attempted,reentries=reentered,
        expired=expired,blocked=blocked,ambiguousReentryStops=ambiguous,requiredBars=checked,missingBars=missing,
        missedEntries=missed,completedReentryTrades=len(pnl),reentryPnlINR=float(sum(pnl)),
        cashInterestINR=interest,tradeLog=trades,curve=curve)

def test():
    dates=pd.bdate_range("2022-01-03",periods=8)
    c=pd.DataFrame({"A":[100,105,98,106,108,110,110,110]},index=dates,dtype=float)
    e=pd.DataFrame({"A":[100]*8},index=dates,dtype=float)
    h=pd.DataFrame({"A":[102,107,104,108,110,112,112,112]},index=dates,dtype=float)
    l=pd.DataFrame({"A":[98,103,97,102,105,108,108,108]},index=dates,dtype=float)
    o=pd.DataFrame({"A":[100,104,98,105,107,109,110,110]},index=dates,dtype=float)
    d=str(dates[0].date());end=str(dates[-1].date())
    choices={d:[dict(symbol="A",sector="X",state="watch",priority=90)]}
    a=run(c,e,h,l,o,choices,{},d,end,0,BASES[0],"OHLC",True)
    assert a["stops"]==1 and a["reentries"]==1 and a["tradeLog"][0]["exit"]==98
    assert abs(a["finalCapital"]-(CAPITAL*2/3+CAPITAL/3*98/105*110/105))<1e-6
    b=run(c,e,h,l,o,choices,{},d,end,0,BASES[0],"adverse_HLC",True)
    assert b["reentries"]==1 and b["tradeLog"][0]["exit"]==97
    assert b["finalCapital"]<a["finalCapital"]
    missing=run(c,e,h,l,o*float("nan"),choices,{},d,end,0,BASES[0],"OHLC",True)
    assert missing["status"].startswith("UNAVAILABLE")
    l2=l.copy();l2.iloc[3,0]=98
    x=run(c,e,h,l2,o,choices,{},d,end,0,BASES[0],"OHLC",True)
    assert x["ambiguousReentryStops"]==1 and x["stops"]==2
    print("PASS: buffered stop gap, next-day breakout gap, adverse HLC sensitivity, no fabricated opens, ambiguous bar ordering.",flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");args=p.parse_args()
    test()
    if args.self_test:return
    OUT.mkdir(exist_ok=True)
    prior=json.loads((PREV/"report.json").read_text(encoding="utf8"))
    g=next(r for r in prior["results"] if r["name"]=="G1_control" and r["costPct"]==.5)
    start=pd.Timestamp(g["start"]);end=pd.Timestamp(g["end"])
    cache=pd.read_pickle("prices_hlc.pkl")
    c=cache["close"].sort_index();now=datetime.now(IST);latest=str(c.index[-1].date())
    quality,_=freshness(cache.get("refresh_meta"),latest,now)
    usable=c.index if quality["verified"] else c.index[:-1]
    usable=usable[usable<pd.Timestamp(now.date())] if (now.hour,now.minute)<(15,45) else usable[usable<=pd.Timestamp(now.date())]
    if not len(usable) or end>usable[-1]:raise ValueError("Original period unavailable or unverified")
    if c.index[0]>start-pd.Timedelta(days=400):raise ValueError("Insufficient warmup")
    md=pd.read_csv("sectors.csv");mapping=dict(zip(md.Symbol.str.strip().str.upper(),md.Sector.str.strip()))
    allowed,asof=read_eligible();eligible=set(allowed)
    sliced={k:v.loc[v.index<=end] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
    print("Reconstructing frozen ranking once; no download.",flush=True)
    radar=build(sliced,mapping,eligible,asof,snapshot_limit=None)
    c=sliced["close"].sort_index();h=sliced["high"].reindex_like(c);l=sliced["low"].reindex_like(c)
    c=c.where(np.isfinite(c)&(c>0)&np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0))
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    o=sliced.get("open");o=o.reindex_like(c) if isinstance(o,pd.DataFrame) else c*float("nan")
    macro=read_js("macro_data.js","MACRO_DATA");choices={};regimes={}
    for t in c.loc[start:end].index:
        d=str(t.date());snap=radar["dates"][d];ms=macro_snapshot(d,macro);regimes[d]=snap["regime"]
        choices[d]=[dict(symbol=r["symbol"],sector=r["sector"],state=r["state"],priority=rotation_priority(r,macro_score(r["sector"],ms))) for r in dashboard_rank(snap["rows"],ms,eligible)]
    results=[]
    for cost in (.005,.01):
        for cfg in BASES:
            for mode,re in (("control",False),("adverse_HLC",False),("adverse_HLC",True),("OHLC",True)):
                name=cfg["name"]+"_"+mode+("_reentry" if re else "")
                if mode=="control":r=control(c,e,h,l,o,choices,regimes,start,end,cost,cfg)
                else:r=run(c,e,h,l,o,choices,regimes,start,end,cost,cfg,mode,re)
                r.update(name=name,costPct=100*cost,settings=cfg,fillMode=mode,reentryEnabled=re)
                tag=name+("_base" if cost==.005 else "_stress")
                if r["status"]!="OK":
                    print(tag,"UNAVAILABLE; required bars missing:",r.get("missingBars"),"/",r.get("requiredBars"),flush=True)
                    results.append({k:r.get(k) for k in ("name","status","costPct","settings","missingBars","requiredBars")})
                    continue
                pd.DataFrame(r.pop("tradeLog")).to_csv(OUT/(tag+"_trades.csv"),index=False)
                pd.DataFrame(r.pop("curve")).to_csv(OUT/(tag+"_equity.csv"),index=False)
                results.append(r)
                print(f"{tag:38s} CAGR {r['cagrPct']:.2f}% | DD {r['maxDrawdownPct']:.2f}% | 2024+ {r['recent2024OnwardPct']:.2f}% | trades {r['completedTrades']} | reentries {r.get('reentries',0)} | ambiguous {r.get('ambiguousReentryStops',0)} | final INR {r['finalCapital']:,.2f}",flush=True)
    write_json(OUT/"report.json",dict(initialCapital=CAPITAL,eligibilityAsOf=asof,results=results,limitations=[
      "No same-day re-entry using completed daily candle high. Requires time-ordered intraday candles. Next trading day only, stop based on prior completed EMA20 minus 1%.",
      "Adverse HLC uses session low for exit and high for reentry: sensitivity reference, not actual executable prices or guaranteed lower bound on realized portfolio CAGR. OHLC uses gap-aware reference fills but is unavailable when required opens missing.",
      "When high and low touch both thresholds on reentry day, assume adverse stop after entry; actual order unknown.",
      "Reserve stopped position slot/sector and proceeds for one session, expire if no breakout; adaptive variant blocks new entries and reentries in weak/unknown breadth based on prior close. Existing holdings retain stop rule. No leverage.",
      "Fixed 0.5% and 1% round-trip costs, assumed 6% effective annual cash rate where applicable; no taxes, settlement, slippage beyond references or liquidity model. Current eligible universe bias and legacy forward fills remain.",
      "Exploratory comparison on already studied period, no independent validation."]))
    print("Report:",OUT/"report.json",flush=True)

if __name__=="__main__":main()
