"""Forward model portfolio from archived Trinity ranking snapshots; no broker orders.
Replay starts at 100 on 2026-12-08 close, not at the historical backtest balance.
Only completed sessions are published; never substitute today's picks for past picks.
"""
from pathlib import Path
import json
import math
import pandas as pd
import numpy as np
from recommendation_journal import atomic
from top_one_ema20_research import dashboard_rank

START="2026-12-08"
YEAR_START="2027-01-01"
COST=.005
CASH_RATE=.06
OUT=Path("trinity_performance_data.js")
ARCHIVE=Path("trinity_performance_signals")

def good(x):
    return math.isfinite(x) and x>0

def archived_rank(d):
    path=ARCHIVE/(d+".json")
    if path.exists():
        data=json.loads(path.read_text(encoding="utf8"))
        if data.get("date")!=d or data.get("version")!=1:
            raise ValueError("Invalid Trinity signal archive "+d)
        return data["ranked"]
    # The existing immutable Rotation journal records the same eligible tiers
    # and full input row. Recompute the original unrounded ordering.
    path=Path("recommendation_journal")/d/"rotation_v9_rank2.json"
    if not path.exists():return None
    data=json.loads(path.read_text(encoding="utf8"))
    ctx=data.get("context",{})
    if (data.get("date")!=d or data.get("source")!="Rotation" or
        ctx.get("scannerVersion")!=9 or ctx.get("rankingVersion")!=2 or
        not ctx.get("eligibilityAsOf") or ctx["eligibilityAsOf"]>d or
        not isinstance(ctx.get("macro"),dict)):return None
    rows=[r["detail"] for r in data["rows"]]
    return [{"symbol":r["symbol"],"sector":r["sector"]} for r in
            dashboard_rank(rows,ctx["macro"],{r["symbol"] for r in rows})]

def capture(panel):
    if not panel.get("verified") or panel.get("retained") or panel.get("preview"):return
    d=panel["date"]
    if d<START:return
    ARCHIVE.mkdir(exist_ok=True)
    path=ARCHIVE/(d+".json")
    if not path.exists():
        atomic(path,{"version":1,"date":d,"ranked":[
            {"symbol":r["symbol"],"sector":r["sector"]} for r in panel["ranked"]
            if panel["prices"].get(r["symbol"],{}).get("fresh")]})

def replay(close,ema,rank_for,start=START):
    """Cash and fractional units, target 1/3 equity at signal close, no rebalance.
    Net sale-cost valuation; 5 losses -> 1/6 for 10 signal sessions incl trigger.
    Refuse to bridge missing archive/held marks rather than invent performance.
    """
    cash=100.; pos={}; pending=[]; exits=set(); streak=0; until=-1
    curve=[]; last=None; reason=""
    for i,t in enumerate(close.loc[start:].index):
        d=str(t.date())
        if i==0 and d!=start:
            reason="Inception close missing";break
        ranks=rank_for(d)
        if ranks is None:
            reason="Archived ranking missing for "+d;break
        def quote(s,frame=close):
            return float(frame.at[t,s]) if s in frame.columns else float("nan")
        required=set(pos)|{s for s,_,_ in pending}
        if any(not good(quote(s)) or not good(quote(s,ema)) for s in required):
            reason="Missing verified price or EMA for "+d;break
        if last is not None:
            cash*=math.exp(math.log1p(CASH_RATE)*(t-last).days/365.2425)
        last=t
        sold=set()
        for s in list(pos):
            if s not in exits:continue
            p=pos.pop(s);net=p["units"]*quote(s)*(1-COST/2)
            cash+=net;sold.add(s);exits.remove(s)
            streak=streak+1 if net<p["paid"] else 0
            if streak>=5:
                until=max(until,i+10);streak=0
        for s,sector,budget in pending:
            if s in pos or len(pos)>=3 or sector in {p["sector"] for p in pos.values()}:
                raise ValueError("Invalid pending allocation")
            budget=min(budget,cash)
            if budget<=0:continue
            pos[s]={"sector":sector,"paid":budget,"units":budget/(quote(s)*(1+COST/2))}
            cash-=budget
        pending=[]
        for s in pos:
            if quote(s)<quote(s,ema):exits.add(s)
        eq=cash+sum(p["units"]*quote(s)*(1-COST/2) for s,p in pos.items())
        if not good(eq):raise ValueError("Invalid model equity")
        curve.append([d,eq,sorted(pos),cash])
        weight=1/6 if i<until else 1/3
        remaining=cash; sectors={p["sector"] for p in pos.values()}
        for r in ranks:
            if len(pos)+len(pending)>=3 or remaining<=1e-9:break
            s,sector=r["symbol"],r["sector"]
            if not sector or s in pos or s in sold or sector in sectors:continue
            if any(s==x[0] for x in pending):continue
            if not good(quote(s)) or not good(quote(s,ema)):
                reason="Missing candidate price or EMA for "+d;break
            budget=min(eq*weight,remaining)
            pending.append((s,sector,budget));sectors.add(sector);remaining-=budget
        if reason:break
    return curve,reason

def metrics(curve):
    result={"1d":None,"3d":None,"1w":None,"1m":None,"6m":None,
            "since":None,"inceptionCagr":None,"yearReturn":None,"yearCagr":None,
            "annualizedProvisional":True}
    if not curve:return result
    d=pd.Timestamp(curve[-1][0]);v=curve[-1][1]
    def pct(base):return 100*(v/base-1)
    def annual(base,days):
        if days<=0:return None
        try:
            a=100*math.expm1(math.log(v/base)*365.2425/days)
            return a if math.isfinite(a) else None
        except OverflowError:return None
    def before(target):
        if target<pd.Timestamp(curve[0][0]):return None
        return next((r[1] for r in reversed(curve) if pd.Timestamp(r[0])<=target),None)
    for key,n in (("1d",1),("3d",3)):
        if len(curve)>n:result[key]=pct(curve[-n-1][1])
    for key,delta in (("1w",pd.DateOffset(days=7)),("1m",pd.DateOffset(months=1)),("6m",pd.DateOffset(months=6))):
        base=before(d-delta)
        if base is not None:result[key]=pct(base)
    days=(d-pd.Timestamp(START)).days
    result.update(since=pct(100.),inceptionCagr=annual(100.,days),
                  annualizedProvisional=days<365)
    # Reporting reset only; positions, pending orders and loss streak continue.
    if d>=pd.Timestamp(YEAR_START):
        base=before(pd.Timestamp(YEAR_START)-pd.Timedelta(days=1))
        if base is not None:
            result["yearReturn"]=pct(base)
            result["yearCagr"]=annual(base,(d-pd.Timestamp(YEAR_START)).days)
    return result

def update(cache,panel):
    capture(panel)
    if not panel.get("verified") or panel.get("retained") or panel.get("preview"):
        return
    end=panel["date"]
    c=cache["close"].sort_index().loc[:end]
    h=cache["high"].reindex_like(c);l=cache["low"].reindex_like(c)
    c=c.where(np.isfinite(c)&(c>0)&np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0))
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    curve,reason=replay(c,e,archived_rank)
    if not curve and not reason:reason="Inception history unavailable"
    latest=curve[-1][0] if curve else None
    data={"version":1,"start":START,"yearStart":YEAR_START,"date":latest,
          "target":end,"complete":latest==end and not reason,
          "reason":reason,"costPct":COST*100,"cashRatePct":CASH_RATE*100,
          "rows":curve,"metrics":metrics(curve)}
    atomic(OUT,data,"window.TRINITY_PERFORMANCE_DATA=")
    print("Trinity performance:",latest or "unavailable",reason,flush=True)

def self_test():
    t=pd.to_datetime(["2026-12-08","2026-12-09","2026-12-10","2026-12-11"])
    c=pd.DataFrame({"A":[100,100,110,110],"B":[100,100,90,90],
                    "C":[100,100,100,100]},index=t,dtype=float)
    ranks=[{"symbol":s,"sector":s} for s in "ABC"]
    curve,reason=replay(c,c*.8,lambda d:ranks)
    assert not reason and len(curve)==4 and curve[0][1]==100
    assert curve[0][2]==[] and curve[1][2]==["A","B","C"]
    assert abs(curve[2][1]-curve[1][1])<.01
    assert metrics(curve)["1m"] is None and metrics(curve)["yearCagr"] is None
    gap,reason=replay(c,c*.8,lambda d:None if d=="2026-12-10" else ranks)
    assert len(gap)==2 and "2026-12-10" in reason
    m=metrics([["2026-12-08",100],["2026-12-31",110],["2027-01-04",121]])
    assert abs(m["yearReturn"]-10)<1e-9 and abs(m["since"]-21)<1e-9
    print("PASS: inception, next-close fills, portfolio netting, missing archive, reporting reset.")

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    if args.self_test:self_test()
    else:
        from recommendation_journal import read_js
        update(pd.read_pickle("prices_hlc.pkl"),read_js("strategy_g_panel_data.js","STRATEGY_G_PANEL_DATA") or {})
