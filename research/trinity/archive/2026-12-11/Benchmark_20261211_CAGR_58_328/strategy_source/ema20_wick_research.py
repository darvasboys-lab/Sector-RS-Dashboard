"""Standalone EMA20 wick-reclaim backtest. No dashboard or broker writes.
Uses existing local history or an independent Yahoo OHLC research cache.
"""
import argparse, json, math, os
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
from eligible_breadth import read_eligible
from smart_shortlist import freshness, IST

OUT=Path("ema20_wick_research")
CAPITAL=1_000_000.
COSTS=(0.,.005,.01)
RRS=(1,2,3)

def finite(x):return bool(np.isfinite(x) and x>0)
def fmt(x):return "--" if x is None else f"{x:.2f}"
def normalize(cache):
    c=cache["close"].sort_index()
    if not c.index.is_unique or not c.columns.is_unique:raise ValueError("Duplicate bars")
    h=cache["high"].reindex_like(c);l=cache["low"].reindex_like(c)
    valid=np.isfinite(c)&np.isfinite(h)&np.isfinite(l)&(c>0)&(l>0)&(h>=c)&(l<=c)
    c=c.where(valid);h=h.where(valid);l=l.where(valid)
    raw=cache.get("open")
    o=raw.reindex_like(c) if isinstance(raw,pd.DataFrame) else pd.DataFrame(np.nan,index=c.index,columns=c.columns)
    o=o.where(np.isfinite(o)&(o>0)&(o>=l)&(o<=h))
    return c,h,l,o

def signals(c,h,l,o,allowed,start,end,strict):
    # Same weighted relative strength as dashboard, across full universe.
    rs=sum(w*c.pct_change(n,fill_method=None) for n,w in ((63,.4),(126,.2),(189,.2),(252,.2))).rank(axis=1,pct=True)*100
    names=sorted(set(allowed)&set(c.columns))
    if not names:raise ValueError("No eligible stocks in cache")
    c=c[names];h=h[names];l=l[names];o=o[names];rs=rs[names]
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    e50=c.ewm(span=50,adjust=False,min_periods=50).mean()
    # Define uptrend using only prior session: rising EMA20, above EMA50,
    # previous close above EMA20. Evaluate wick against both previous and
    # final session EMA20 to avoid a moving-line ambiguity.
    trend=(c.shift(1)>e.shift(1))&(e.shift(1)>e50.shift(1))&(e.shift(1)>e.shift(6))
    lower=e.where(e<e.shift(1),e.shift(1))
    upper=e.where(e>e.shift(1),e.shift(1))
    # Strong rejection: close in top third of candle range. RS ranks
    # select among simultaneous signals; no extra absolute RS threshold.
    rng=h-l
    proxy=trend&(l<lower)&(c>upper)&(rng>0)&((c-l)>=rng*(2/3))&rs.notna()
    # Full body stays above EMA20, so actual penetration is wick only.
    exact=proxy&(o>upper)
    p=proxy.loc[start:end];x=exact.loc[start:end]
    observed=int((p&o.loc[start:end].notna()).to_numpy().sum())
    total=int(p.to_numpy().sum())
    coverage=100*observed/total if total else None
    mask=x if strict else p
    result={}
    for day,row in mask.iterrows():
        members=row.index[row].tolist()
        if not members:continue
        ranked=sorted(members,key=lambda s:(-float(rs.at[day,s]),s))
        s=ranked[0]
        result[day]={"symbol":s,"stop":float(l.at[day,s]),"signalClose":float(c.at[day,s]),
                     "signalEMA20":float(e.at[day,s]),"rs":float(rs.at[day,s]),"candidates":len(ranked)}
    return result,{"hlcCandidates":total,"genuineOpenCandidates":observed,"strictCandidates":int(x.to_numpy().sum()),"signalOpenCoveragePct":coverage,"candidateDays":len(result)}

def exit_fill(hi,lo,op,stop,target,strict):
    # Genuine opening gaps first; no hindsight selection of intraday order.
    if finite(op):
        if op<=stop:return op,"gap stop",False
        if op>=target:return target,"gap target (limit)",False
    if lo<=stop:
        both=hi>=target
        # With no open, adverse-low fill is a deliberately punitive
        # sensitivity, NOT a claimed achievable historical stop price.
        return (stop if finite(op) else lo),"stop",both
    if hi>=target:return target,"target",False
    return None,None,False

def simulate(c,h,l,o,choices,start,end,rr,cost,strict):
    days=c.loc[start:end].index
    if len(days)<2:raise ValueError("Insufficient test sessions")
    cash=CAPITAL;pos=None;pending=None;trades=[];curve=[]
    ambiguous=missing=missing_op=skips=held_days=gap_stops=0
    half=cost/2
    for i,t in enumerate(days):
        had=pos is not None
        if pos:
            s=pos["symbol"];hi=h.at[t,s];lo=l.at[t,s];cl=c.at[t,s];op=o.at[t,s]
            if not all(finite(v) for v in (hi,lo,cl)):
                missing+=1
            else:
                if not finite(op):missing_op+=1
                fill,reason,both=exit_fill(hi,lo,op,pos["stop"],pos["target"],strict)
                ambiguous+=int(both)
                if fill is not None:
                    net=pos["units"]*fill*(1-half)
                    gap_stops+=int(reason=="gap stop")
                    trades.append({k:v for k,v in pos.items() if k not in ("units","mark","i")}|
                                  {"exitDate":str(t.date()),"exit":float(fill),"exitReason":reason,
                                   "heldSessions":i-pos["i"],"netPct":100*(net/pos["capital"]-1),"pnl":net-pos["capital"],"ambiguous":both})
                    cash=net;pos=None
                else:pos["mark"]=float(cl)
        # Signal after prior close; execute at next session CLOSE, same
        # convention as our earlier research. Ignore entry-day high/low.
        # Conditional entry if close remains above wick low; this is a
        # close-based execution approximation, not an intraday order.
        if pending is not None and pos is None:
            s=pending["symbol"];entry=c.at[t,s]
            if finite(entry) and entry>pending["stop"]:
                risk=float(entry-pending["stop"])
                pos={**pending,"entry":float(entry),"entryDate":str(t.date()),"i":i,
                     "riskPct":100*risk/entry,"target":float(entry+rr*risk),
                     "capital":cash,"units":cash/(entry*(1+half)),"mark":float(entry)}
                cash=0.
            else:skips+=1
            pending=None
        if had or pos:held_days+=1
        mark=cash if pos is None else pos["units"]*pos["mark"]*(1-half)
        curve.append({"date":str(t.date()),"equity":float(mark),"holding":pos["symbol"] if pos else ""})
        if pos is None and i<len(days)-2 and t in choices:
            pending={**choices[t],"signal":str(t.date())}
    vals=np.array([CAPITAL]+[x["equity"] for x in curve]);dd=vals/np.maximum.accumulate(vals)-1
    years=(days[-1]-days[0]).days/365.2425
    pnl=np.array([x["pnl"] for x in trades]);pct=np.array([x["netPct"] for x in trades])
    wins=pnl[pnl>0];losses=pnl[pnl<0];annual={};prev=CAPITAL
    for year,rows in pd.DataFrame(curve).groupby(lambda i:curve[i]["date"][:4]):
        v=float(rows.equity.iloc[-1]);annual[year]=100*(v/prev-1);prev=v
    return {"rr":rr,"costPct":100*cost,"finalCapital":float(vals[-1]),"cagrPct":float(((vals[-1]/CAPITAL)**(1/years)-1)*100),
            "maxDrawdownPct":float(dd.min()*100),"trades":len(trades),
            "winRatePct":100*len(wins)/len(pnl) if len(pnl) else None,
            "avgTradePct":float(pct.mean()) if len(pct) else None,
            "profitFactor":float(wins.sum()/-losses.sum()) if len(losses) else None,
            "exposurePct":100*held_days/len(days),"avgRiskPct":float(np.mean([x["riskPct"] for x in trades])) if trades else None,
            "missingHeldHLC":missing,"missingHeldOpen":missing_op,"ambiguousBothHit":ambiguous,"gapStops":gap_stops,"skippedEntries":skips,
            "openPosition":pos["symbol"] if pos else None,"annualReturnsPct":annual,"tradeLog":trades,"curve":curve}

def self_test():
    assert exit_fill(120,80,100,90,110,True)==(90,"stop",True)
    assert exit_fill(120,80,85,90,110,True)==(85,"gap stop",False)
    assert exit_fill(120,80,115,90,110,True)==(110,"gap target (limit)",False)
    assert exit_fill(120,80,np.nan,90,110,False)==(80,"stop",True)
    d=pd.bdate_range("2022-01-03",periods=5)
    c=pd.DataFrame({"A":[100.,101.,108.,120.,120.]},index=d)
    h=pd.DataFrame({"A":[105.,140.,110.,130.,125.]},index=d)
    l=pd.DataFrame({"A":[95.,80.,99.,105.,115.]},index=d)
    o=c.copy()
    choices={d[0]:{"symbol":"A","stop":95.,"signalClose":100.,"rs":99.}}
    r=simulate(c,h,l,o,choices,d[0],d[-1],1,0.,True)
    assert r["trades"]==1 and r["tradeLog"][0]["entry"]==101 and r["tradeLog"][0]["exit"]==107
    assert r["tradeLog"][0]["exitDate"]==str(d[2].date()) and abs(r["finalCapital"]-CAPITAL*107/101)<1e-6
    print("PASS: next-close entry, wick stop, target, gap stop, conservative same-bar ordering and 100% compounding.",flush=True)

def download(cache,allowed,end,years):
    from yahoo_refresh import fetch_batch
    from datetime import timedelta
    # Independent adjusted OHLC from Yahoo: never overwrite production cache.
    mapping=pd.read_csv("sectors.csv")
    names=sorted(set(mapping.Symbol.str.strip().str.upper())&set(cache["close"].columns))
    start=(end-pd.DateOffset(years=years)-pd.Timedelta(days=450)).strftime("%Y-%m-%d")
    exclusive=(end+pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    dest=OUT/"independent_ohlc.pkl"
    if dest.exists():
        saved=pd.read_pickle(dest)
        if saved.get("request")==[start,exclusive,names]:
            print("Reusing independent OHLC research cache",flush=True);return saved
    frames={}
    for i in range(0,len(names),50):
        batch=names[i:i+50]
        try:frames.update(fetch_batch(batch,start,exclusive))
        except Exception as exc:print("Yahoo batch error:",type(exc).__name__,flush=True)
        print(f"Independent OHLC: {i+len(batch)}/{len(names)} requested; {len(frames)} histories received",flush=True)
    missing=[s for s in names if s not in frames or frames[s].index.max()<end]
    for i in range(0,len(missing),25):
        if len(missing)<=.2*len(names):break
        batch=missing[i:i+25]
        try:
            new=fetch_batch(batch,start,exclusive)
            for s,f in new.items():
                if s not in frames or f.index.max()>=frames[s].index.max():frames[s]=f
        except Exception:pass
    if len(frames)<.8*len(names):raise RuntimeError("Independent Yahoo history coverage below 80%; not saving incomplete research cache.")
    fresh=sum(f.index.max()==end for f in frames.values())
    if fresh<.8*len(names):raise RuntimeError("Independent Yahoo end-session coverage below 80%; not saving incomplete research cache.")
    result={field:pd.concat({s:f[field] for s,f in frames.items()},axis=1).sort_index().loc[:end] for field in ("close","high","low","open")}
    result["request"]=[start,exclusive,names]
    pd.to_pickle(result,str(dest)+".tmp");os.replace(str(dest)+".tmp",dest)
    return result

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--years",type=int,default=6)
    ap.add_argument("--end")
    ap.add_argument("--download-history",action="store_true",help="Independent genuine OHLC research cache from Yahoo; production unchanged")
    ap.add_argument("--self-test",action="store_true")
    args=ap.parse_args();self_test()
    if args.self_test:return
    if args.years<1:raise ValueError("Years must be positive")
    OUT.mkdir(exist_ok=True)
    cache=pd.read_pickle("prices_hlc.pkl");dates=cache["close"].sort_index().index
    now=datetime.now(IST);last=dates[-1].strftime("%Y-%m-%d")
    quality,_=freshness(cache.get("refresh_meta"),last,now)
    if not quality["verified"]:dates=dates[:-1]
    cutoff=pd.Timestamp(now.date())
    dates=dates[dates<cutoff] if (now.hour,now.minute)<(15,45) else dates[dates<=cutoff]
    if args.end:dates=dates[dates<=pd.Timestamp(args.end)]
    if not len(dates):raise ValueError("No historical completed-session dates")
    end=dates[-1];start=end-pd.DateOffset(years=args.years)
    allowed,asof=read_eligible()
    if args.download_history:cache=download(cache,allowed,end,args.years)
    c,h,l,o=normalize(cache);c=c.loc[:end];h=h.reindex_like(c);l=l.reindex_like(c);o=o.reindex_like(c)
    if c.index[0]>start-pd.Timedelta(days=365):raise ValueError("Requested test plus warmup unavailable")
    actual=c.loc[start:end].index
    print("Period:",actual[0].date(),"to",actual[-1].date(),"| eligible:",len(allowed),"| initial capital: INR",int(CAPITAL),flush=True)
    results=[];diagnostics={}
    for strict in (True,False):
        mode="strict_OHLC" if strict else "HLC_proxy"
        choices,diag=signals(c,h,l,o,allowed,start,end,strict);diagnostics[mode]=diag
        print(mode,diag,flush=True)
        if strict and (diag["signalOpenCoveragePct"] is None or diag["signalOpenCoveragePct"]<95):
            print("Strict OHLC unavailable: <95% candidate open coverage. Run --download-history.",flush=True);continue
        if strict and not choices:
            print("No strict wick candidates.",flush=True)
        for rr in RRS:
            for cost in COSTS:
                r=simulate(c,h,l,o,choices,start,end,rr,cost,strict)
                tag=f"{mode}_R{rr}_{int(cost*10000):03d}bp"
                r["mode"]=mode;r["status"]="INCOMPLETE" if r["missingHeldHLC"] or (strict and r["missingHeldOpen"]) else ("PROXY_ONLY" if not strict else "RESEARCH")
                pd.DataFrame(r.pop("tradeLog")).to_csv(OUT/(tag+"_trades.csv"),index=False)
                pd.DataFrame(r.pop("curve")).to_csv(OUT/(tag+"_equity.csv"),index=False)
                results.append(r)
                print(f"{mode:11} 1:{rr} cost {cost*100:.2f}% | CAGR {r['cagrPct']:.2f}% | DD {r['maxDrawdownPct']:.2f}% | Final INR {r['finalCapital']:,.2f} | trades {r['trades']} | win {fmt(r['winRatePct'])}% | PF {fmt(r['profitFactor'])} | risk {fmt(r['avgRiskPct'])}% | both hit {r['ambiguousBothHit']} | missing HLC/open {r['missingHeldHLC']}/{r['missingHeldOpen']} | {r['status']}",flush=True)
    report={"strategy":"EMA20 wick reclaim; rising EMA20 above EMA50; prior close above EMA20; reclaim close top third; strict body above both prior/final EMA20; highest weighted RS","start":str(actual[0].date()),"end":str(actual[-1].date()),"initialCapital":CAPITAL,"eligibleAsOf":asof,"source":"independent Yahoo OHLC" if args.download_history else "existing dashboard cache","diagnostics":diagnostics,"results":results,"limitations":["100% capital one position; fractional adjusted units, no leverage, no tax or liquidity model.","Signal at close; next-session close entry conditional on price above wick low. Entry-day range not used. Target fixed at entry plus R times risk.","Opening gap below stop exits at open; both barriers hit in one bar assumes stop first. Gap target filled at limit. Missing open proxy assumes adverse low for stop; strict results with missing held opens labeled incomplete.","Current eligibility applied historically; survivorship/selection bias. Existing HLC may contain legacy forward-filled values. Independent download uses unfilled OHLC.","No exact intraday fills, no holdout, no future performance guarantee. Final position marked net of estimated sale cost. Missing held HLC makes report incomplete."]}
    tmp=OUT/"report.json.tmp";tmp.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf8");os.replace(tmp,OUT/"report.json")
    print("Report:",OUT/"report.json",flush=True)
if __name__=="__main__":main()
