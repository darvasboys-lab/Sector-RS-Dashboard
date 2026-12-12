"""Exploratory diversified fallen-leader portfolios, no network or live trades."""
import json
import math
import os
from pathlib import Path
import numpy as np
import pandas as pd
from eligible_breadth import read_eligible

START="2020-12-08"
END="2026-12-08"
PERIODS=(("2020-22",START,"2022-12-31"),("2023-24","2023-01-01","2024-12-31"),("2025-26","2025-01-01",END))
CAPITAL=1_000_000
MAX_POS=8
WEIGHT=.075
SECTOR_CAP=.15
GROSS_CAP=.60
HOLD=60
OUT=Path("fallen_leaders_research")

def features(cache,mapping,eligible):
    c=cache["close"].sort_index()
    if not c.index.is_unique or not c.columns.is_unique:raise ValueError("Duplicate cache labels")
    c=c.loc[c.index<=pd.Timestamp(END),c.columns.intersection(list(mapping))].where(lambda x:np.isfinite(x)&(x>0))
    h=cache["high"].reindex_like(c);l=cache["low"].reindex_like(c)
    valid=np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0)
    c=c.where(valid);h=h.where(valid);l=l.where(valid)
    if c.index.min()>pd.Timestamp(START)-pd.Timedelta(days=400) or c.index.max()<pd.Timestamp("2026-12-01"):raise ValueError("Need six-year cache plus warmup")
    rank=sum(w*c.pct_change(k,fill_method=None) for k,w in ((63,.4),(126,.2),(189,.2),(252,.2))).rank(axis=1,pct=True)*100
    names=[s for s in c.columns if s in eligible]
    if not names:raise ValueError("No eligible cached stocks")
    c,h,l,rank=[x[names] for x in (c,h,l,rank)]
    e20,e50,e200=[c.ewm(span=k,adjust=False,min_periods=k).mean() for k in (20,50,200)]
    periods=c.index.to_period("M")
    hi=h.groupby(periods).max();lo=l.groupby(periods).min();cl=c.groupby(periods).last()
    counts=c.notna().groupby(periods).sum();total=pd.Series(1,index=c.index).groupby(periods).sum()
    final=c.loc[~periods.duplicated(keep="last")].copy();final.index=periods[~periods.duplicated(keep="last")]
    p=((hi+lo+cl)/3).where(counts.ge(.8*total,axis=0)&final.reindex(cl.index).notna());p.iloc[0]=np.nan
    s1=(2*p-hi).reindex(periods-1);pivot=p.reindex(periods-1)
    s1.index=c.index;pivot.index=c.index
    same=pd.Series(periods,index=c.index).eq(pd.Series(periods,index=c.index).shift()).to_numpy()[:,None]
    high=h.rolling(63,min_periods=63).max()
    draw=1-c/high
    # Prior 10-session baseline, rather than RS after the fall.
    oldrs=rank.shift(10)
    prior_clean=(c>=e20).where(c.notna()&e20.notna()).rolling(126,min_periods=110).mean().shift(10)
    quality=(oldrs>=85)&(prior_clean>=.70)&(c.shift(10)>e200.shift(10))&(e200.shift(10)>e200.shift(30))
    # Broad market gate: same current-universe limitation as the existing lab.
    v=c.notna()&e200.notna()
    breadth=sum(((c>x)&v).sum(axis=1) for x in (e20,e50,e200))/(3*v.sum(axis=1).replace(0,np.nan))*100
    base=quality&(draw>=.08)&(draw<=.25)&(c>=50)&(pivot/c>=1.06)&(s1>0)
    base=base.mul(breadth>=40,axis=0).fillna(False)
    broke=(c<s1)&(c.shift(1)>=s1)&same
    below_reversal=(c<s1)&(c.shift(1)<s1)&(c>c.shift(1))&(c>=l+(h-l)*.65)&same
    reclaimed=(c>=s1)&(c.shift(1)<s1)&same
    masks=[(base&sig).to_numpy(dtype=bool) for sig in (broke,below_reversal,reclaimed)]
    return dict(dates=c.index,names=names,sectors=[mapping[s] for s in names],close=c.to_numpy(dtype=float),target=pivot.to_numpy(dtype=float),
        score=(.7*oldrs+.3*prior_clean*100).to_numpy(dtype=float),masks=masks,breadth=breadth.to_numpy(dtype=float))

def simulate(d,mode,start,end,emergency=.15,cost=.005):
    dates=d["dates"];px=d["close"];mask=d["masks"][mode];sector=d["sectors"]
    days=np.flatnonzero((dates>=pd.Timestamp(start))&(dates<=pd.Timestamp(end)))
    if len(days)<2:raise ValueError("Insufficient sessions")
    cash=float(CAPITAL);pos={};sells={};buys=[];trades=[];curve=[];missing=0;reject=0
    hwm=float(CAPITAL);pause_until=-1;basket_events=0;half=cost/2;last=int(days[-1])
    def valid(x):return np.isfinite(x) and x>0
    def sell(j,t,reason):
        nonlocal cash
        p=pos.pop(j);v=float(px[t,j]);proceeds=p["qty"]*v*(1-half);cash+=proceeds
        pnl=proceeds-p["paid"]
        trades.append(dict(symbol=d["names"][j],sector=sector[j],signal=str(dates[p["signal"]].date()),entryDate=str(dates[p["t"]].date()),exitDate=str(dates[t].date()),entry=p["entry"],exit=v,quantity=p["qty"],pnl=pnl,returnPct=100*pnl/p["paid"],reason=reason))
    for t in days:
        t=int(t)
        for j,reason in list(sells.items()):
            if j not in pos:sells.pop(j,None);continue
            if valid(px[t,j]):sell(j,t,reason);sells.pop(j,None)
        for j,qty,target,signal in buys:
            if j in pos or len(pos)>=MAX_POS or not valid(px[t,j]):reject+=1;continue
            fill=float(px[t,j]);paid=qty*fill*(1+half)
            if paid>cash:reject+=1;continue
            # Order size is fixed on signal day; never use future price to
            # retrospectively filter losers. Price gaps can drift above caps.
            cash-=paid;pos[j]=dict(qty=qty,paid=paid,entry=fill,mark=fill,t=t,signal=signal,target=target)
        buys=[]
        for j,p in list(pos.items()):
            v=px[t,j]
            if not valid(v):missing+=1;continue
            p["mark"]=float(v)
            if t==last:sell(j,t,"Period end");sells.pop(j,None);continue
            if j in sells:continue
            if emergency is not None and v<=p["entry"]*(1-emergency):sells[j]="Emergency exit"
            elif v>=p["target"]:sells[j]="Original monthly pivot"
            elif t-p["t"]>=HOLD:sells[j]="Time exit"
        equity=cash+sum(p["qty"]*p["mark"] for p in pos.values())
        curve.append((str(dates[t].date()),equity))
        # Portfolio brake. Exit on next close, so 8% is a trigger, not a
        # guaranteed maximum loss. Reset reference only after cooldown.
        if t>=pause_until and not pos and pause_until>=0:
            hwm=equity;pause_until=-1
        hwm=max(hwm,equity)
        if pause_until<0 and pos and equity<=.92*hwm:
            basket_events+=1;pause_until=t+20
            for j in pos:sells[j]="Portfolio drawdown brake"
        if t>=last-1 or pause_until>=0 or len(pos)>=MAX_POS:continue
        gross=sum(p["qty"]*p["mark"] for p in pos.values())
        exposure={}
        for j,p in pos.items():exposure[sector[j]]=exposure.get(sector[j],0)+p["qty"]*p["mark"]
        budget=cash;slots=MAX_POS-len(pos)
        candidates=sorted(np.flatnonzero(mask[t]),key=lambda j:(-np.nan_to_num(d["score"][t,j],nan=-1),d["names"][j]))
        for j in candidates:
            if slots<=0:break
            if j in pos or not valid(px[t,j]):continue
            signal=float(px[t,j]);target=float(d["target"][t,j])
            if not valid(target) or target<=signal:continue
            allocation=min(WEIGHT*equity,GROSS_CAP*equity-gross,SECTOR_CAP*equity-exposure.get(sector[j],0),budget/1.10)
            qty=int(max(0,allocation)/signal)
            if qty<=0:continue
            buys.append((int(j),qty,target,t));gross+=qty*signal;exposure[sector[j]]=exposure.get(sector[j],0)+qty*signal;budget-=qty*signal*1.10;slots-=1
    eq=np.array([CAPITAL]+[v for _,v in curve])
    returns=np.array([r["returnPct"] for r in trades]);w=returns[returns>0];los=returns[returns<0]
    profit=sum(max(0,x["pnl"]) for x in trades);loss=-sum(min(0,x["pnl"]) for x in trades)
    years=max((dates[days[-1]]-dates[days[0]]).days/365.25,1/365.25)
    net=eq[-1]/CAPITAL-1
    return dict(trades=len(trades),netPct=float(net*100),cagr=float(((1+net)**(1/years)-1)*100),
                maxDD=float((eq/np.maximum.accumulate(eq)-1).min()*100),
                winPct=float((returns>0).mean()*100) if len(returns) else None,
                payoff=float(w.mean()/-los.mean()) if len(w) and len(los) else None,
                pf=float(profit/loss) if loss>0 else None,avgTradePct=float(returns.mean()) if len(returns) else None,
                missingHeldBars=missing,unclosed=len(pos),rejected=reject,portfolioBrakes=basket_events,
                curve=curve,tradeLog=trades)

def summary(r):return {k:v for k,v in r.items() if k not in ("curve","tradeLog")}
def fmt(v):return "--" if v is None else f"{v:.2f}"
def test():
    dates=pd.bdate_range("2021-01-01",periods=6)
    px=np.array([[100],[98],[103],[111],[112],[112]],dtype=float)
    mask=np.zeros_like(px,dtype=bool);mask[0]=True
    d=dict(dates=dates,names=["T"],sectors=["A"],close=px,target=np.full_like(px,110),score=np.full_like(px,90),masks=[mask])
    x=simulate(d,0,str(dates[0].date()),str(dates[-1].date()),None,0)
    assert x["trades"]==1 and x["tradeLog"][0]["entry"]==98 and x["tradeLog"][0]["exit"]==112
    assert x["tradeLog"][0]["quantity"]==750 and x["netPct"]>0
    print("Synthetic next-close and sizing tests passed.",flush=True)

def main():
    test()
    eligible,asof=read_eligible();m=pd.read_csv("sectors.csv")
    d=features(pd.read_pickle("prices_hlc.pkl"),dict(zip(m.Symbol.str.strip().str.upper(),m.Sector.str.strip())),set(eligible))
    OUT.mkdir(exist_ok=True);rows=[]
    for mode,entry in enumerate(("S1 breakdown","Below-S1 reversal","S1 reclaim")):
        for stop in (.15,None):
            for period,start,end in (*PERIODS,("Full six years",START,END)):
                for cost in ((.005,.01) if period=="2025-26" else (.005,)):
                    r=simulate(d,mode,start,end,stop,cost)
                    item=dict(entry=entry,emergencyStopPct=15 if stop else None,period=period,costPct=cost*100,**summary(r));rows.append(item)
                    print(entry,"emergency",stop,period,"cost",cost,":", " | ".join(k+"="+fmt(r[k]) for k in ("trades","netPct","cagr","maxDD","winPct","payoff","pf","avgTradePct","portfolioBrakes","missingHeldBars","unclosed")),flush=True)
                    if period=="Full six years":
                        tag=str(mode)+"_"+("emergency" if stop else "basket_only")
                        pd.DataFrame(r["tradeLog"]).to_csv(OUT/(tag+"_trades.csv"),index=False)
                        pd.DataFrame(r["curve"],columns=["date","equity"]).to_csv(OUT/(tag+"_equity.csv"),index=False)
    report=dict(universe=len(d["names"]),eligibilityAsOf=asof,actualEnd=str(d["dates"][-1].date()),
                status="Exploratory only; no new independent holdout after previous research.",
                assumptions=dict(capital=CAPITAL,maxPositions=MAX_POS,positionPct=7.5,sectorPct=15,grossPct=60,portfolioBrakePct=8,cooldownSessions=20,holdSessions=HOLD),
                limitations=["Current eligible universe: selection/survivorship bias; historical market caps and circuits unavailable.","Adjusted daily prices; cache may include legacy forward fills; reference execution at next close; caps may drift with gaps or price appreciation.","No historical fundamental/news screening, correlation clustering, true liquidity or slippage simulation beyond fixed costs.","The portfolio brake is not a guaranteed loss limit. Historical periods have been examined before; forward paper testing is required."],results=rows)
    tmp=OUT/"report.json.tmp";tmp.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf8");os.replace(tmp,OUT/"report.json")
    print("Exploratory report saved:",OUT/"report.json",flush=True)

if __name__=="__main__":main()
