"""Strategy G sector entry protection research. No production changes.
Uses the original G1 engine for all static filters; a minimal copy of the
same engine for loss-streak pauses, with exact baseline parity checks.
"""
import argparse, json, math, hashlib
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
import rotation_g_research as g
from rotation_portfolio_research import write_json
from top_one_ema20_research import CAPITAL, dashboard_rank, valid
from sector_catchup import build
from eligible_breadth import read_eligible
from recommendation_journal import macro_snapshot, macro_score, rotation_priority, read_js, IST
from smart_shortlist import freshness
from g_riders_combined_research import metrics

OUT=Path("strategy_g_sector_protection")
CFG=dict(name="G1_control",weight=1/3)
# Predeclared comparisons. No thresholds fitted to drawdown dates.
FILTERS=("sector_above20","sector_ema20_rising","sector_rs_stable5",
         "sector_rs_not_weakening","peer_breadth50","peer_breadth60",
         "sector_breadth_not_falling","peer_positive_momentum",
         "confirmed_or_emerging","ema20_and_breadth50","ema20_rs_breadth",
         "weak_market_and_weak_sector")

def pause_sim(c,e,h,l,o,choices,regimes,start,end,cost,cfg):
    days=c.loc[start:end].index
    cash=CAPITAL;pos={};pending=[];sell={};trades=[];curve=[]
    interest=0.;half=cost/2;missing=missed=delayed=0
    loss_streak=0;pause_until=-1;pause_events=0;paused_sessions=0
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
            nonlocal cash,loss_streak,pause_until,pause_events
            p=pos.pop(s);net=p["units"]*v*(1-half);cash+=net
            sell.pop(s,None)
            loss_streak=loss_streak+1 if net<p["paid"] else 0
            if cfg.get("loss_limit") and loss_streak>=cfg["loss_limit"]:
                pause_until=max(pause_until,i+cfg["pause_days"]);pause_events+=1;loss_streak=0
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
        curve.append(dict(date=d,equity=equity,cash=cash,invested=invested,holding=";".join(sorted(pos)),exitPending=";".join(sorted(sell)),regime=reg,cashInterestCumulative=interest))
        if i<pause_until:paused_sessions+=1
        if i>=len(days)-2 or len(pos)>=3 or braking or i<cool_until or i<pause_until:continue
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
        cashInterestINR=interest,weakDays=weak_days,weakFullyCashDays=weak_cash_days,brakeEvents=brakes,
        exitCounts={reason:sum(r["exitReason"]==reason for r in trades) for reason in set(r["exitReason"] for r in trades)},
        winRatePct=float((pn>0).mean()*100) if len(pn) else None,
        profitFactor=float(gross_win/gross_loss) if gross_loss>0 else None,
        missingHeldBars=missing,missedEntryFills=missed,delayedExitBars=delayed,
        intradayChecked=intraday_checked,intradayMissing=intraday_missing,
        openPositions=list(pos),tradeLog=trades,curve=curve,pauseEvents=pause_events,pausedSessions=paused_sessions)

def sector_features(c,mapping,eligible):
    """Equal-weight daily return sector proxies, not official indices.
    Membership is fixed to current eligibility. No backfilled returns.
    Require at least 4 members and 60% observable coverage on each date.
    """
    c=c.loc[:,c.columns.intersection(list(mapping))]
    rs=sum(w*c.pct_change(n,fill_method=None) for n,w in ((63,.4),(126,.2),(189,.2),(252,.2))).rank(axis=1,pct=True)*100
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    ret=c.pct_change(fill_method=None)
    result={}
    for sec in sorted(set(mapping.values())):
        names=[s for s in c.columns if s in eligible and mapping[s]==sec]
        if len(names)<4:continue
        req=max(3,math.ceil(.6*len(names)))
        r=ret[names];ok=r.notna().sum(axis=1)>=req
        daily=r.mean(axis=1).where(ok)
        # Carry the index level through an unavailable day internally
        # but mask signals on it and require a complete recent window.
        idx=100*(1+daily.fillna(0)).cumprod()
        em=idx.ewm(span=20,adjust=False,min_periods=20).mean()
        complete=ok.rolling(20,min_periods=20).sum().eq(20)
        v=c[names].notna()&e[names].notna()
        breadth=(100*((c[names]>e[names])&v).sum(axis=1)/v.sum(axis=1).replace(0,np.nan)).where(v.sum(axis=1)>=req)
        sr=rs[names]
        comparable=sr.notna()&sr.shift(5).notna()
        same_ct=comparable.sum(axis=1)
        delta=(sr-sr.shift(5)).where(comparable).mean(axis=1).where(same_ct>=req)
        srmean=sr.mean(axis=1).where(sr.notna().sum(axis=1)>=req)
        result[sec]=pd.DataFrame(dict(above=(idx/em-1).where(complete),slope=(em/em.shift(5)-1).where(complete&complete.shift(5,fill_value=False)),
                              rs=srmean,rsDelta=delta,breadth=breadth,breadthDelta=breadth-breadth.shift(5)))
    return result

def keep(r,f,reg,kind):
    def num(x):return x is not None and np.isfinite(x)
    def ge(x,v):return num(x) and x>=v
    def gt(x,v):return num(x) and x>v
    def at(k):return f.get(k,np.nan)
    health=r.get("health"); checks=r.get("sectorChecks") or {}
    if kind=="sector_above20":return ge(at("above"),0)
    if kind=="sector_ema20_rising":return ge(at("above"),0) and ge(at("slope"),0)
    if kind=="sector_rs_stable5":return ge(at("rsDelta"),0)
    if kind=="sector_rs_not_weakening":
        return num(at("rs")) and num(at("rsDelta")) and (at("rs")>=60 or at("rsDelta")>=-5)
    if kind=="peer_breadth50":return ge(health,50)
    if kind=="peer_breadth60":return ge(health,60)
    if kind=="sector_breadth_not_falling":
        return num(at("breadth")) and num(at("breadthDelta")) and (at("breadth")>=60 or at("breadthDelta")>=-10) and at("breadth")>=50
    if kind=="peer_positive_momentum":return gt(checks.get("median"),0) and gt(r.get("sector5"),0)
    if kind=="confirmed_or_emerging":return r["state"]!="independent"
    if kind=="ema20_and_breadth50":return keep(r,f,reg,"sector_above20") and keep(r,f,reg,"peer_breadth50")
    if kind=="ema20_rs_breadth":return keep(r,f,reg,"ema20_and_breadth50") and keep(r,f,reg,"sector_rs_not_weakening")
    if kind=="weak_market_and_weak_sector":
        return reg in ("Strong","Selective") or (keep(r,f,reg,"sector_above20") and keep(r,f,reg,"peer_breadth60"))
    raise ValueError(kind)

def episode(r):
    curve=pd.DataFrame(r["curve"]).set_index("date")
    x=curve.loc["2021-10-11":"2022-03-22","equity"]
    if len(x)<2:return {}
    a=x.to_numpy();dd=a/np.maximum.accumulate(a)-1
    return dict(episodeReturnPct=float(100*(a[-1]/a[0]-1)),
                episodeMaxDDPct=float(100*dd.min()),
                oct11_to_feb14Pct=float(100*(x.loc["2022-02-14"]/x.iloc[0]-1)) if "2022-02-14" in x.index else None,
                episodeTroughDate=str(x.index[np.argmin(dd)]))

def test():
    g.tests()
    t=pd.bdate_range("2021-01-01",periods=10)
    c=pd.DataFrame({"A":[100,100,90,80,85,90,85,80,90,95],"B":[100]*10},index=t,dtype=float)
    e=c*0+95
    choices={str(d.date()):[dict(symbol="A",sector="X",state="watch",priority=100)] for d in t}
    a=g.sim(c,e,c,c,c,choices,{},t[0],t[-1],.005,CFG)
    b=pause_sim(c,e,c,c,c,choices,{},t[0],t[-1],.005,CFG)
    assert a["curve"]==b["curve"] and a["tradeLog"]==b["tradeLog"]
    z=pause_sim(c,e,c,c,c,choices,{},t[0],t[-1],.005,{**CFG,"loss_limit":1,"pause_days":3})
    assert z["pauseEvents"]>=1 and z["pausedSessions"]>=1
    r=dict(health=55,state="emerging",sector5=1,sectorChecks={"median":1})
    f=dict(above=.02,slope=.01,rs=62,rsDelta=-6,breadth=55,breadthDelta=-11)
    assert keep(r,f,"Weak","sector_above20") and keep(r,f,"Weak","peer_breadth50")
    assert not keep(r,f,"Weak","sector_rs_stable5")
    assert not keep(r,f,"Weak","sector_breadth_not_falling")
    assert not keep(r,f,"Weak","weak_market_and_weak_sector")
    assert keep(r,f,"Strong","weak_market_and_weak_sector")
    assert not keep(r,{},"Strong","sector_above20")
    # No future leakage in sector features: perturb final observation and
    # verify the preceding signals remain identical.
    t=pd.bdate_range("2020-01-01",periods=300)
    x=pd.DataFrame({s:np.arange(300,dtype=float)+100+j for j,s in enumerate("ABCD")},index=t)
    mp=dict.fromkeys("ABCD","X")
    aa=sector_features(x,mp,set("ABCD"))["X"]
    x.iloc[-1]=1
    bb=sector_features(x,mp,set("ABCD"))["X"]
    pd.testing.assert_frame_equal(aa.iloc[:-1],bb.iloc[:-1])
    print("PASS: loss pause engine parity, causal sector features, filter thresholds and no future leakage.",flush=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--self-test",action="store_true")
    args=ap.parse_args();test()
    if args.self_test:return
    saved=json.loads((g.OUT/"report.json").read_text(encoding="utf8"))
    prior=next(r for r in saved["results"] if r["name"]=="G1_control" and abs(r["costPct"]-.5)<1e-9)
    start=pd.Timestamp(prior["start"]);end=pd.Timestamp(prior["end"])
    cache=pd.read_pickle("prices_hlc.pkl")
    raw=cache["close"].sort_index();now=datetime.now(IST)
    quality,_=freshness(cache.get("refresh_meta"),str(raw.index[-1].date()),now)
    idx=raw.index if quality["verified"] else raw.index[:-1]
    idx=idx[idx<pd.Timestamp(now.date())] if (now.hour,now.minute)<(15,45) else idx[idx<=pd.Timestamp(now.date())]
    if end not in idx or raw.index[0]>start-pd.Timedelta(days=400):raise ValueError("Original G1 period or warmup unavailable")
    m=pd.read_csv("sectors.csv");mapping=dict(zip(m.Symbol.str.strip().str.upper(),m.Sector.str.strip()))
    allowed,asof=read_eligible();eligible=set(allowed)
    sliced={k:v.loc[v.index<=end] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
    raw=raw.loc[:end];h=sliced["high"].reindex_like(raw);l=sliced["low"].reindex_like(raw)
    c=raw.where(np.isfinite(raw)&(raw>0)&np.isfinite(h)&np.isfinite(l)&(h>=raw)&(l<=raw)&(l>0))
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    o=sliced.get("open");o=o.reindex_like(c) if isinstance(o,pd.DataFrame) else c*float("nan")
    print("Period:",start.date(),"to",end.date(),"| eligibility",asof,"| names",len(eligible),flush=True)
    print("Building original G ranking and causal sector histories once...",flush=True)
    radar=build(sliced,mapping,eligible,asof,snapshot_limit=None)
    features=sector_features(c,mapping,eligible)
    macro=read_js("macro_data.js","MACRO_DATA")
    original={};regimes={};filtered={k:{} for k in FILTERS}
    for t in c.loc[start:end].index:
        d=str(t.date());snap=radar["dates"][d];ms=macro_snapshot(d,macro);reg=snap["regime"];regimes[d]=reg
        rows=dashboard_rank(snap["rows"],ms,eligible)
        original[d]=[]
        for k in FILTERS:filtered[k][d]=[]
        for r in rows:
            rr=dict(symbol=r["symbol"],sector=r["sector"],state=r["state"],priority=rotation_priority(r,macro_score(r["sector"],ms)))
            original[d].append(rr)
            f=features.get(r["sector"]);v=f.loc[t].to_dict() if f is not None else {}
            for k in FILTERS:
                if keep(r,v,reg,k):filtered[k][d].append(rr)
    del radar,sliced,cache,features,raw
    assert CFG==next(x for x in g.MODES_G if x["name"]=="G1_control")
    total=sum(map(len,original.values()))
    OUT.mkdir(exist_ok=True)
    results=[]
    specs=[("G1_control",original,CFG),("G1_cash6",original,{**CFG,"cash_rate":.06})]
    for k in FILTERS:specs.append((k,filtered[k],{**CFG,"cash_rate":.06}))
    for n,d in ((3,5),(3,10),(5,10)):
        specs.append((f"loss_pause_{n}trades_{d}days",original,{**CFG,"cash_rate":.06,"loss_limit":n,"pause_days":d}))
    for cost in (.005,.01):
        baseline=g.sim(c,e,h,l,o,original,regimes,start,end,cost,CFG)
        parity=pause_sim(c,e,h,l,o,original,regimes,start,end,cost,CFG)
        assert baseline["curve"]==parity["curve"] and baseline["tradeLog"]==parity["tradeLog"],"Pause engine changed original behavior"
        print("Full history pause-engine parity: PASS",flush=True)
        if cost==.005:
            print("Saved G1 parity:", "PASS" if abs(baseline["finalCapital"]-prior["finalCapital"])<.01 and baseline["completedTrades"]==prior["completedTrades"] else "DIFFERENT: compare matched control",flush=True)
        cash_control=None
        for name,ch,cfg in specs:
            engine=pause_sim if cfg.get("loss_limit") else g.sim
            r=baseline.copy() if name=="G1_control" else engine(c,e,h,l,o,ch,regimes,start,end,cost,cfg)
            if name=="G1_cash6":cash_control=r
            r.update(episode(r))
            m=metrics([x["equity"] for x in r["curve"]],[x["date"] for x in r["curve"]])
            r["longestUnderwaterSessions"]=m["longestUnderwaterSessions"]
            r["drawdownPeakDate"]=m["drawdownPeakDate"];r["drawdownTroughDate"]=m["drawdownTroughDate"]
            r.update(label=name,settings=dict(cfg),blockedCandidatePct=100*(1-sum(map(len,ch.values()))/total) if total else 0,
                     candidateDays=sum(bool(x) for x in ch.values()),
                     cagrDifferenceVsCash6=r["cagrPct"]-cash_control["cagrPct"] if cash_control else None,
                     ddImprovementVsCash6=r["maxDrawdownPct"]-cash_control["maxDrawdownPct"] if cash_control else None)
            tag=name+("_base" if cost==.005 else "_stress")
            pd.DataFrame(r.pop("tradeLog")).to_csv(OUT/(tag+"_trades.csv"),index=False)
            pd.DataFrame(r.pop("curve")).to_csv(OUT/(tag+"_equity.csv"),index=False)
            results.append(r)
            print(f"{name:34s} cost {cost*100:.2f}% | CAGR {r['cagrPct']:7.2f}% | DD {r['maxDrawdownPct']:7.2f}% | 2021-22 episode DD {r.get('episodeMaxDDPct',float('nan')):7.2f}% | 2024+ {r['recent2024OnwardPct']:7.2f}% | trades {r['completedTrades']:3d} | invested {r['avgCapitalInvestedPct']:5.1f}% | blocked {r['blockedCandidatePct']:5.1f}% | missing {r['missingHeldBars']} | cash interest {r['cashInterestINR']:,.0f} | paused {r.get('pausedSessions',0)}",flush=True)
            print("  Annual:",{y:round(v,2) for y,v in r["annualReturnsPct"].items()},"| worst DD dates",r["drawdownPeakDate"],r["drawdownTroughDate"],"| longest underwater",r["longestUnderwaterSessions"],flush=True)
    for cost in (.5,1.):
        rows=[r for r in results if r["costPct"]==cost]
        print(f"\n=== COST {cost:.2f}% | HIGHEST CAGR WITH DD <=25% ===",flush=True)
        top=sorted((r for r in rows if r["maxDrawdownPct"]>=-25 and not r["missingHeldBars"] and not r["delayedExitBars"]),key=lambda r:-r["cagrPct"])
        if not top:print("None",flush=True)
        for r in top:print(r["label"],f"CAGR {r['cagrPct']:.2f}% | DD {r['maxDrawdownPct']:.2f}%",flush=True)
    write_json(OUT/"report.json",dict(start=str(start.date()),end=str(end.date()),eligibilityAsOf=asof,eligibleCount=len(eligible),
        savedG1Cagr=prior["cagrPct"],results=results,
        limitations=["Original G1 candidate ranking, next-close fills, EMA20 exits, 3 different sectors and 1/3 allocation preserved. Filters remove candidates only, never force sell. Loss pause counts consecutive realized losing closed trades (order is original engine processing order) and pauses new signals for fixed sessions including trigger day. Already scheduled purchases may execute on trigger day.",
         "Sector proxy is equal-weight daily returns of currently eligible sector stocks, not official index; coverage >=60% and at least four sector members. RS is original weighted percentile, change over 5 sessions on same comparable peers. Missing required features block entries except conditional weak-market rule outside weak markets.",
         "Every filter uses same assumed 6% annual idle cash accrual, compared to G1_cash6 to isolate entry filtering. Not actual liquid-fund NAV or redemption costs.",
         "Original saved G1 vs current data mismatch may persist. Historical eligibility and retrospective threshold selection are limitations. No independent holdout. Drawdown episode dates diagnostic only, not entry signals. Missing held bars are flagged; original stale-mark convention retained. No liquidity/tax modeling beyond fixed costs."]))
    pd.DataFrame(results).to_csv(OUT/"comparison.csv",index=False)
    print("Report:",OUT/"report.json","|",OUT/"comparison.csv",flush=True)
if __name__=="__main__":main()
