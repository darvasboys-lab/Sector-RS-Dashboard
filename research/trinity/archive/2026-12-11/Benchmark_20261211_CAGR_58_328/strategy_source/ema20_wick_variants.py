"""Research-only wick reclaim sensitivity grid. No network or production writes."""
import argparse, json, os
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import ema20_wick_research as base
from eligible_breadth import read_eligible
from smart_shortlist import freshness, IST

OUT=Path("ema20_wick_variants")
CAPITAL=base.CAPITAL

def candidate_grid(c,h,l,o,allowed,mapping,start,end):
    rs=sum(w*c.pct_change(n,fill_method=None) for n,w in ((63,.4),(126,.2),(189,.2),(252,.2))).rank(axis=1,pct=True)*100
    names=sorted(set(allowed)&set(c.columns))
    c,h,l,o,rs=[v[names] for v in (c,h,l,o,rs)]
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    e50=c.ewm(span=50,adjust=False,min_periods=50).mean()
    trend=(c.shift(1)>e.shift(1))&(e.shift(1)>e50.shift(1))&(e.shift(1)>e.shift(6))
    lower=e.where(e<e.shift(1),e.shift(1))
    upper=e.where(e>e.shift(1),e.shift(1))
    rng=h-l
    proxy=trend&(l<lower)&(c>upper)&(rng>0)&((c-l)>=rng*(2/3))&rs.notna()
    strict=proxy&(o>upper)
    # Sector rank: mean of member RS, using only data available at signal
    # close. At least four eligible members with known RS that day.
    groups={}
    for s in names:
        sec=mapping.get(s)
        if isinstance(sec,str) and sec:groups.setdefault(sec,[]).append(s)
    sector_mean={}
    for sec,members in groups.items():
        if len(members)>=4:
            sub=rs[members];sector_mean[sec]=sub.mean(axis=1).where(sub.count(axis=1)>=4)
    sector_rank=pd.DataFrame(sector_mean,index=c.index).rank(axis=1,pct=True)*100
    result={}
    for day,row in proxy.loc[start:end].iterrows():
        members=row.index[row].tolist()
        if not members:continue
        ranked=[]
        for s in sorted(members,key=lambda s:(-float(rs.at[day,s]),s)):
            opening=o.at[day,s];close=float(c.at[day,s]);low=float(l.at[day,s])
            wick_ok=base.finite(opening) and min(opening,close)>low and min(opening,close)-low>=2*abs(close-opening)
            sec=mapping.get(s,"")
            sr=sector_rank.at[day,sec] if sec in sector_rank.columns else np.nan
            ranked.append(dict(symbol=s,stop=low,signalClose=close,signalEMA20=float(e.at[day,s]),rs=float(rs.at[day,s]),
                               strict=bool(strict.at[day,s]),longWick=bool(wick_ok),sector=sec,
                               sectorTop=bool(np.isfinite(sr) and sr>=80)))
        result[day]=ranked
    return result

def choose(grid,strict,minrs=0,sector=False,wick=False):
    result={}
    for day,rows in grid.items():
        selected=[r for r in rows if (not strict or r["strict"]) and r["rs"]>=minrs and
                  (not sector or r["sectorTop"]) and (not wick or r["longWick"])]
        if selected:
            r=selected[0]
            result[day]={k:r[k] for k in ("symbol","stop","signalClose","signalEMA20","rs","sector")}
            result[day]["candidates"]=len(selected)
    return result

def simulate(c,h,l,o,choices,start,end,rr,cost,entry_mode="close",cap=None,weight=1.):
    days=c.loc[start:end].index
    cash=CAPITAL;pos=None;pending=None;trades=[];curve=[]
    half=cost/2
    ambiguous=missing=missing_open=missed=gap=held=cap_skips=missing_entry_open=0
    def settle(t,i,fill,reason,both):
        nonlocal cash,pos,gap,ambiguous
        net=pos["units"]*fill*(1-half);paid=pos["paid"]
        cash+=net;gap+=int(reason=="gap stop");ambiguous+=int(both)
        trades.append(dict(symbol=pos["symbol"],signal=pos["signal"],entryDate=pos["entryDate"],
                           exitDate=str(t.date()),entry=pos["entry"],stop=pos["stop"],target=pos["target"],
                           riskPct=pos["riskPct"],exit=float(fill),exitReason=reason,heldSessions=i-pos["i"],
                           netPct=100*(net/paid-1),pnl=net-paid,ambiguous=both))
        pos=None
    def manage(t,i):
        nonlocal missing,missing_open
        s=pos["symbol"];hi=h.at[t,s];lo=l.at[t,s];cl=c.at[t,s];op=o.at[t,s]
        if not all(base.finite(v) for v in (hi,lo,cl)):
            missing+=1;return
        if not base.finite(op):missing_open+=1
        fill,reason,both=base.exit_fill(hi,lo,op,pos["stop"],pos["target"],True)
        if fill is not None:settle(t,i,fill,reason,both)
        else:pos["mark"]=float(cl)
    def enter(t,i):
        nonlocal cash,pos,pending,missed,cap_skips,missing_entry_open
        r=pending;pending=None;s=r["symbol"]
        v=(o if entry_mode=="open" else c).at[t,s]
        if not base.finite(v):
            missed+=1;missing_entry_open+=int(entry_mode=="open");return False
        if v<=r["stop"]:missed+=1;return False
        risk=float(v-r["stop"]);riskpct=100*risk/v
        # Candidate fixed on signal close. A cap may reject its fill,
        # but never choose a different stock with hindsight of next prices.
        if cap is not None and riskpct>cap+1e-10:cap_skips+=1;return False
        paid=cash*weight;cash-=paid
        pos={**r,"paid":paid,"units":paid/(v*(1+half)),"entry":float(v),
             "entryDate":str(t.date()),"i":i,"mark":float(v),"target":float(v+rr*risk),"riskPct":float(riskpct)}
        return True
    for i,t in enumerate(days):
        had=pos is not None
        if pos:manage(t,i)
        entered=False
        if pending is not None and pos is None:
            entered=enter(t,i)
            # Open entry is exposed immediately; close entry is not.
            if entered and entry_mode=="open":manage(t,i)
        if had or entered or pos:held+=1
        equity=cash if pos is None else cash+pos["units"]*pos["mark"]*(1-half)
        curve.append((str(t.date()),float(equity),pos["symbol"] if pos else ""))
        if pos is None and i<len(days)-2 and t in choices:pending={**choices[t],"signal":str(t.date())}
    eq=np.array([CAPITAL]+[r[1] for r in curve]);dd=eq/np.maximum.accumulate(eq)-1
    years=(days[-1]-days[0]).days/365.2425
    pnl=np.array([r["pnl"] for r in trades]);wins=pnl[pnl>0];losses=pnl[pnl<0]
    recent=[i for i,t in enumerate(days) if t>=pd.Timestamp("2024-01-01")]
    if recent:
        j=recent[0];r_eq=eq[j:];recent_return=100*(r_eq[-1]/r_eq[0]-1)
        recent_dd=100*(r_eq/np.maximum.accumulate(r_eq)-1).min()
    else:recent_return=recent_dd=None
    return dict(finalCapital=float(eq[-1]),cagrPct=float(((eq[-1]/CAPITAL)**(1/years)-1)*100),
                maxDrawdownPct=float(dd.min()*100),recent2024ReturnPct=None if recent_return is None else float(recent_return),
                recent2024DrawdownPct=None if recent_dd is None else float(recent_dd),
                trades=len(trades),winRatePct=100*len(wins)/len(pnl) if len(pnl) else None,
                profitFactor=float(wins.sum()/-losses.sum()) if len(losses) else None,
                avgRiskPct=float(np.mean([r["riskPct"] for r in trades])) if trades else None,
                exposurePct=100*held/len(days),missingHeldHLC=missing,missingHeldOpen=missing_open,
                missingEntryOpen=missing_entry_open,capSkips=cap_skips,skippedEntries=missed,
                ambiguousBothHit=ambiguous,gapStops=gap,openPosition=pos["symbol"] if pos else None,
                tradeLog=trades,curve=curve)

def parity(c,h,l,o,grid,allowed,start,end,strict):
    a,diag=base.signals(c,h,l,o,allowed,start,end,strict)
    b=choose(grid,strict)
    assert [(d,r["symbol"],r["stop"]) for d,r in a.items()]==[(d,r["symbol"],r["stop"]) for d,r in b.items()], "Candidate parity failed"
    for rr in (1,2,3):
        old=base.simulate(c,h,l,o,a,start,end,rr,.005,strict)
        new=simulate(c,h,l,o,b,start,end,rr,.005)
        for key in ("finalCapital","cagrPct","maxDrawdownPct","trades","missingHeldHLC","missingHeldOpen","ambiguousBothHit"):
            assert abs(old[key]-new[key])<=max(1e-7,abs(old[key])*1e-10), (strict,rr,key,old[key],new[key])
    print("Original control parity: PASS", "strict" if strict else "relaxed", "| signal open coverage",diag["signalOpenCoveragePct"],flush=True)

def self_test():
    base.self_test()
    d=pd.bdate_range("2022-01-03",periods=5)
    c=pd.DataFrame({"A":[100.,101.,108.,120.,120.]},index=d)
    h=pd.DataFrame({"A":[105.,140.,110.,130.,125.]},index=d)
    l=pd.DataFrame({"A":[95.,80.,99.,105.,115.]},index=d)
    o=c.copy()
    ch={d[0]:{"symbol":"A","stop":95.,"signalClose":100.,"rs":99.}}
    full=simulate(c,h,l,o,ch,d[0],d[-1],1,0.)
    half=simulate(c,h,l,o,ch,d[0],d[-1],1,0.,weight=.5)
    assert abs(full["finalCapital"]-CAPITAL*107/101)<1e-6
    assert abs(half["finalCapital"]-(CAPITAL/2+CAPITAL/2*107/101))<1e-6
    reject=simulate(c,h,l,o,ch,d[0],d[-1],2,0.,cap=3)
    assert reject["capSkips"]==1 and reject["finalCapital"]==CAPITAL
    opened=simulate(c,h,l,o,ch,d[0],d[-1],2,0.,"open")
    assert opened["trades"]==1 and opened["tradeLog"][0]["exitDate"]==str(d[1].date()) and opened["tradeLog"][0]["exit"]==95
    assert opened["ambiguousBothHit"]==1
    print("PASS: fractional sizing, idle cash, actual-entry stop cap, open entry same-day stop-first.",flush=True)

def variants():
    # Predeclared one-factor comparisons at 1:2; retain all three controls.
    # Combination is an exploratory hypothesis, not a holdout.
    result=[]
    def add(name,rr=2,entry="close",cap=None,weight=1.,minrs=0,sector=False,wick=False):
        result.append(dict(name=name,rr=rr,entry=entry,cap=cap,weight=weight,minrs=minrs,sector=sector,wick=wick))
    for rr in (1,2,3):add(f"control_R{rr}",rr)
    add("next_open",entry="open")
    for cap in (2,3,4,5):add(f"cap{cap}",cap=cap)
    for minrs in (90,95):add(f"RS{minrs}",minrs=minrs)
    add("top_sector",sector=True)
    add("wick2x",wick=True)
    add("size50",weight=.5);add("size33",weight=1/3)
    for rr in (2,3):
        for entry in ("close","open"):
            for weight in (1.,.5,1/3):
                tag=f"R{rr}_{entry}_cap3_size{round(weight*100)}"
                add(tag,rr,entry,3,weight)
                add(tag+"_RS90",rr,entry,3,weight,minrs=90)
                add(tag+"_RS90_sector",rr,entry,3,weight,minrs=90,sector=True)
                add(tag+"_RS90_sector_wick2x",rr,entry,3,weight,minrs=90,sector=True,wick=True)
    # deduplicate exact parameter sets (names kept in declaration order)
    seen=set();out=[]
    for v in result:
        key=tuple(v[k] for k in ("rr","entry","cap","weight","minrs","sector","wick"))
        if key not in seen:seen.add(key);out.append(v)
    return out

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--end",default="2026-12-08",help="Pinned to previous baseline; change only for a new study")
    ap.add_argument("--years",type=int,default=6)
    ap.add_argument("--self-test",action="store_true")
    args=ap.parse_args();self_test()
    if args.self_test:return
    cache=pd.read_pickle("prices_hlc.pkl")
    idx=cache["close"].sort_index().index
    now=datetime.now(IST);last=idx[-1].strftime("%Y-%m-%d")
    quality,_=freshness(cache.get("refresh_meta"),last,now)
    if not quality["verified"]:idx=idx[:-1]
    cutoff=pd.Timestamp(now.date())
    idx=idx[idx<cutoff] if (now.hour,now.minute)<(15,45) else idx[idx<=cutoff]
    idx=idx[idx<=pd.Timestamp(args.end)]
    if not len(idx):raise ValueError("No eligible completed dates")
    end=idx[-1];start=end-pd.DateOffset(years=args.years)
    if str(end.date())!=args.end:raise ValueError("Pinned end date unavailable/uncertified; restore original cache or explicitly choose another end.")
    c,h,l,o=base.normalize(cache)
    c=c.loc[:end];h=h.reindex_like(c);l=l.reindex_like(c);o=o.reindex_like(c)
    if c.index[0]>start-pd.Timedelta(days=365):raise ValueError("Insufficient warmup")
    allowed,asof=read_eligible()
    m=pd.read_csv("sectors.csv")
    mapping=dict(zip(m.Symbol.str.strip().str.upper(),m.Sector.str.strip()))
    print("Period:",c.loc[start:end].index[0].date(),"to",end.date(),"eligible:",len(allowed), "eligibility as of:",asof,flush=True)
    grid=candidate_grid(c,h,l,o,allowed,mapping,start,end)
    OUT.mkdir(exist_ok=True)
    results=[];vs=variants()
    for strict in (True,False):
        mode="strict" if strict else "relaxed"
        parity(c,h,l,o,grid,allowed,start,end,strict)
        memo={}
        for v in vs:
            key=(v["minrs"],v["sector"],v["wick"])
            if key not in memo:memo[key]=choose(grid,strict,*key)
            choices=memo[key]
            for cost in (.005,.01):
                r=simulate(c,h,l,o,choices,start,end,v["rr"],cost,v["entry"],v["cap"],v["weight"])
                tag=f"{mode}_{v['name']}_{int(cost*10000):03d}bp"
                pd.DataFrame(r.pop("tradeLog")).to_csv(OUT/(tag+"_trades.csv"),index=False)
                pd.DataFrame(r.pop("curve"),columns=["date","equity","holding"]).to_csv(OUT/(tag+"_equity.csv"),index=False)
                results.append({**v,**r,"mode":mode,"costPct":100*cost,"candidateDays":len(choices),
                                "status":"INCOMPLETE" if r["missingHeldHLC"] or (strict and r["missingHeldOpen"]) else ("RELAXED" if not strict else "RESEARCH")})
        print("Completed",mode,len(vs)*2,"runs",flush=True)
    df=pd.DataFrame(results)
    df.to_csv(OUT/"comparison.csv",index=False)
    def fmt(r):
        return (f"{r['mode']:7} {r['name']:42} CAGR {r['cagrPct']:7.2f}% | DD {r['maxDrawdownPct']:7.2f}% | "
                f"2024+ {r['recent2024ReturnPct']:7.2f}% | trades {r['trades']:3} | win {base.fmt(r['winRatePct'])}% | "
                f"risk {base.fmt(r['avgRiskPct'])}% | missing HLC/O {r['missingHeldHLC']}/{r['missingHeldOpen']} | {r['status']}")
    for cost in (.5,1.):
        rows=[r for r in results if r["costPct"]==cost]
        print(f"\n=== Cost {cost:.2f}%: controls and one-factor tests ===")
        for r in rows:
            if not r["name"].startswith("R"):print(fmt(r))
        for mode in ("strict","relaxed"):
            pool=[r for r in rows if r["mode"]==mode and r["trades"]>=30]
            print(f"\n{mode}: top CAGR (>=30 trades)")
            for r in sorted(pool,key=lambda r:-r["cagrPct"])[:5]:print(fmt(r))
            print(f"{mode}: highest CAGR with drawdown <=30% (>=30 trades)")
            limited=[r for r in pool if r["maxDrawdownPct"]>=-30]
            for r in sorted(limited,key=lambda r:-r["cagrPct"])[:5]:print(fmt(r))
            if not limited:print("None")
    report=dict(start=str(c.loc[start:end].index[0].date()),end=str(end.date()),eligibilityAsOf=asof,eligibleCount=len(allowed),
                initialCapital=CAPITAL,results=results,limitations=[
        "Exploratory parameter search, not a holdout. Current eligibility and sector labels are applied historically. Do not treat best row as validated.",
        "Cap is applied to actual next-session fill, with preselected symbol fixed; no replacement based on future prices. Close execution is a conditional approximation.",
        "Cash earns zero; one position at a time; no leverage. Fractional adjusted units; costs split equally; taxes, liquidity and slippage not modeled beyond cost/gap assumptions.",
        "Open entries require genuine open; exits on entry day included only for open entry. Same-day stop and target assume stop first; missing opens use punitive low on stop. Missing HLC and strict missing held opens flagged.",
        "Strict wick requires body above both prior and final EMA20. Relaxed does not require that. Wick2x needs known open and lower wick >= twice body.",
        "Top sector means mean eligible-member RS in top percentile quintile on signal day with >=4 valid members. 2024+ return is a slice of continuous equity, not an independent test.",
        "Baseline parity verifies against original script on current cache, not against a frozen copy of prior price data."])
    tmp=OUT/"report.json.tmp";tmp.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf8");os.replace(tmp,OUT/"report.json")
    print("\nReport:",OUT/"report.json","| CSV:",OUT/"comparison.csv",flush=True)
if __name__=="__main__":main()
