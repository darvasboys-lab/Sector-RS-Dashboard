"""Sector Catch-Up Radar: causal peer rotation signals and matured outcome evidence.
Current eligibility applied to history (not point-in-time). Independent signal
observations, not a portfolio backtest. No future bars enter setup features.
"""
import json
import os
from collections import defaultdict, deque
import numpy as np
import pandas as pd
from eligible_breadth import read_eligible, calculate
from rotation_patterns import detect
from clean_runner import profile as clean_profile

HORIZON=10
MATURITY=HORIZON+1
LOOKBACK=252
COOLDOWN=10
TARGET=.05
ADVERSE=.03

def prior_r1(c,h,l,freq):
    """Traditional floor R1 from preceding completed calendar period.
    No current-period HLC enters the pivot; require sufficient observations
    and a valid final bar. Exclude the initial potentially partial period.
    """
    periods=c.index.to_period(freq)
    ch=c.groupby(periods).last()
    hi=h.groupby(periods).max()
    lo=l.groupby(periods).min()
    count=c.notna().groupby(periods).sum()
    total=pd.Series(1,index=c.index).groupby(periods).sum()
    last_bar=~periods.duplicated(keep="last")
    final=c.loc[last_bar].copy()
    final.index=periods[last_bar]
    final=final.reindex(ch.index)
    valid=count.ge(total*.8,axis=0)&final.notna()
    r1=(2*(hi+lo+ch)/3-lo).where(valid)
    r1.iloc[0]=np.nan
    previous=r1.reindex(periods-1)
    previous.index=c.index
    return previous

def one_day_reclaim(c,e20):
    # Exactly one completed close below EMA20, then next-session close above.
    # A multi-day breakdown is not treated as a one-day stop-out/re-entry.
    return (c>e20)&(c.shift(1)<e20.shift(1))&(c.shift(2)>=e20.shift(2))

def entry_setups(c,h,l,e10,e20,monthly,yearly,high52,pattern=None,pattern_age=None):
    """Reference trade plans, using only information at the signal close.
    EMA pullbacks are close-based setups; tight bases require a future trigger.
    Targets are known prior highs or R1 levels, not risk multiples.
    """
    d10=(c/e10-1)*100
    d20=(c/e20-1)*100
    structure=(c>=e10)&(c>=e20)&(e10>e20)&(e10>e10.shift(5))&(e20>=e20.shift(5))
    # A breakout above an earlier 20-session high, then a controlled retrace
    # to EMA10 while still holding the breakout zone and EMA20 on closes.
    prior20=h.shift(1).rolling(20,min_periods=20).max()
    breakout=(c>prior20)&(c.shift(1)<=prior20.shift(1))
    breakout_level=prior20.where(breakout).shift(1).ffill(limit=9)
    breakout_age=breakout.shift(1,fill_value=False).rolling(10,min_periods=1).max().eq(1)
    recent_peak=h.rolling(11,min_periods=11).max()
    pullback=(l<=e10*1.01)&(d10>=0)&(d10<=1.5)&(c>=l+(h-l)*.5)
    retest=pullback&~breakout&breakout_age&breakout_level.notna()&(c>=breakout_level*.99)&(c<recent_peak*.99)
    # Prior three daily bars define a tight base; today's close is inside or
    # at its ceiling. This is a pending trigger, not an executed entry.
    base_top=h.rolling(3,min_periods=3).max()
    base_low=l.rolling(3,min_periods=3).min()
    tight=(base_top/base_low-1<=.035)&(d10>=0)&(d10<=2.5)&(base_top/c-1<=.015)&(base_low>=e20*.99)
    near=pullback|((d10>=0)&(d10<=1.0)&(c>=c.shift(1))&(c>=l+(h-l)*.5))
    kind=pd.DataFrame(np.select([retest,near,tight],[2,1,3],default=0),index=c.index,columns=c.columns)
    # Named contraction setups get an explicit conditional breakout plan,
    # with the full post-impulse contraction range, excluding the impulse.
    if pattern is not None and pattern_age is not None:
        for k in range(2,7):
            top=h.rolling(k,min_periods=k).max()
            bottom=l.rolling(k,min_periods=k).min()
            candidate=(pattern_age==k)&(pattern>0)&(d10>=0)&(d10<=2.5)&(top/c-1<=.015)&(top/bottom-1<=.035)
            kind=kind.mask(candidate&(pattern==1),4).mask(candidate&(pattern==2),5)
            base_top=base_top.mask(candidate,top)
            base_low=base_low.mask(candidate,bottom)
    reclaim20=one_day_reclaim(c,e20)
    # Re-entry only after a confirmed reclaim close. A new high trigger
    # is required; do not assume that a stopped-out position still exists.
    reentry=reclaim20&(c>c.shift(1))&(d10>=0)&(d10<=2.5)&(d20<=6)
    kind=kind.mask(reentry,6)
    base_top=base_top.mask(reentry,h)
    base_low=base_low.mask(reentry,l.rolling(2,min_periods=2).min())
    pending=kind>=3
    entry=c.where(~pending,base_top*1.001)
    # Invalidation under the recent structural low AND EMA10, with small
    # buffer; no artificial tight stop to inflate the projected R/R.
    swing_low=l.rolling(3,min_periods=3).min().where(~pending,base_low)
    support=swing_low.where(swing_low<=e10,e10)
    # Preserve the previous structural stop plan; for the reclaim plan
    # use the lower of the two-session shakeout low and current EMA20.
    reclaim_support=base_low.where(base_low<=e20,e20)
    support=support.mask(kind==6,reclaim_support)
    stop=support*.998
    risk=(entry-stop)/entry*100
    # Nearest known overhead reference. A prior high below the entry is
    # irrelevant. If no known overhead level exists, leave R/R unmeasured.
    target=pd.DataFrame(np.nan,index=c.index,columns=c.columns)
    for level in (h.shift(1).rolling(10,min_periods=10).max(),
                  h.shift(1).rolling(20,min_periods=20).max(),
                  high52.shift(1),monthly,yearly):
        above=level.where(level>entry)
        target=target.where(above.isna()|((target.notna())&(target<=above)),above)
    rr=(target-entry)/(entry-stop)
    # Do not chase, buy below EMA20, or label a pending breakout as filled.
    ok=structure&(kind>0)&(d10<=2.5)&(d20<=6)&(entry/e10<=1.025)&(entry/e20<=1.06)&(risk>=.5)&(risk<=3)&(rr>=2)
    return kind,entry,stop,target,risk,rr,ok

def build(cache,mapping,eligible,asof):
    c=cache["close"].sort_index()
    if not c.index.is_unique or not c.columns.is_unique:raise ValueError("Duplicate price dates or symbols")
    c=c.loc[:,c.columns.intersection(list(mapping))].where(lambda x:np.isfinite(x)&(x>0))
    h=cache["high"].reindex_like(c);l=cache["low"].reindex_like(c)
    good=np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0)
    c=c.where(good);h=h.where(good);l=l.where(good)
    # Full-universe long-term RS, same weighted return formula as main dashboard.
    rs=sum(w*c.pct_change(n,fill_method=None) for n,w in ((63,.4),(126,.2),(189,.2),(252,.2))).rank(axis=1,pct=True)*100
    names=[s for s in c.columns if s in eligible]
    if len(c)<300 or not names:raise ValueError("Need 300 sessions and eligible stocks")
    c=c[names];h=h[names];l=l[names];rs=rs[names]
    dates=c.index.strftime("%Y-%m-%d").tolist();n=len(dates);m=len(names)
    e10,e20,e50,e200=[c.ewm(span=k,adjust=False,min_periods=k).mean() for k in (10,20,50,200)]
    clean=clean_profile(c,e10,e20)
    valid=c.notna()&e200.notna()
    breadth=sum(((c>e)&valid).sum(axis=1) for e in (e10,e20,e50,e200))/(4*valid.sum(axis=1).replace(0,np.nan))*100
    regime=np.select([breadth>=60,breadth>=45,breadth.notna()],["Strong","Selective","Weak"],default="Unknown")
    r5=c.pct_change(5,fill_method=None)*100
    r1=c.pct_change(fill_method=None)*100
    r3=c.pct_change(3,fill_method=None)*100
    # Peer momentum must be already present by yesterday, and persist today.
    old5=r5.shift(1)
    old_above=(c>e20).shift(1,fill_value=False)
    old_valid=old5.notna()&e20.shift(1).notna()&c.shift(1).notna()
    old_moved=old_valid&(old5>=3)&old_above
    old_healthy=old_valid&old_above
    now_valid=r5.notna()&e20.notna()&c.notna()
    now_healthy=now_valid&(c>e20)
    d=c.diff()
    gain=d.clip(lower=0).ewm(alpha=1/50,adjust=False,min_periods=50).mean()
    loss=(-d.clip(upper=0)).ewm(alpha=1/50,adjust=False,min_periods=50).mean()
    rsi=100-100/(1+gain/loss.replace(0,np.nan))
    rsi=rsi.mask((loss==0)&(gain>0),100).mask((loss==0)&(gain==0),50)
    rsi=rsi.where(gain.notna()&loss.notna()&c.notna())
    rema=rsi.ewm(span=23,adjust=False,min_periods=23).mean()
    rsi_cross=(rsi>rema)&(rsi.shift(1)<=rema.shift(1))
    reclaim=(c>e10)&(c.shift(1)<=e10.shift(1))
    reclaim20=(c>e20)&(c.shift(1)<=e20.shift(1))
    high3=h.shift(1).rolling(3).max()
    break3=(c>high3)&(c.shift(1)<=high3.shift(1))
    rising=(rsi>rema)&(rsi>rsi.shift(3))&(c>e10)&(r1>0)
    intent=(rsi_cross.astype(np.uint8)+reclaim.astype(np.uint8)+reclaim20.astype(np.uint8)+break3.astype(np.uint8)+rising.astype(np.uint8))
    dist=(c/e20-1)*100
    dist10=(c/e10-1)*100
    monthly=prior_r1(c,h,l,"M")
    yearly=prior_r1(c,h,l,"Y")
    mr=(c/monthly-1)*100
    yr=(c/yearly-1)*100
    high52=h.rolling(252,min_periods=252).max()
    off52=(1-c/high52)*100
    held10=(c>=e10).rolling(20,min_periods=20).sum()
    held20=(c>=e20).rolling(20,min_periods=20).sum()
    complete20=(c.notna()&e10.notna()&e20.notna()).rolling(20,min_periods=20).sum().eq(20)
    # Fresh monthly R1 crossover in the last five sessions, same calendar month.
    same_month=pd.Series(c.index.to_period("M"),index=c.index).eq(pd.Series(c.index.to_period("M"),index=c.index).shift())
    cross_month=(c>=monthly)&(c.shift(1)<monthly)&monthly.notna()
    cross_month &= same_month.to_numpy()[:,None]
    # Prevent the previous month's cross from carrying across a pivot reset.
    fresh_month=cross_month.groupby(c.index.to_period("M")).transform(lambda x:x.rolling(5,min_periods=1).max()).eq(1)
    one_reclaim=one_day_reclaim(c,e20)
    # Exception to the 20/20 holding rule: exactly one below-20 close,
    # yesterday, followed immediately by a reclaim. Other strength gates stay.
    hold20_ok=(held20==20)|(one_reclaim&(held20==19))
    strength=(rs>=80)&(mr>=0)&(yr>=-15)&(off52>=-1e-8)&(off52<=10)&complete20&(held10>=18)&hold20_ok&(e10>e20)&(c>=e10)&(dist>=0)&(dist<=8)&(dist10<=5)
    # Prefer recent confirmation, not a compulsory RSI crossover on the exact day.
    intent=intent+fresh_month.astype(np.uint8)
    pattern,pattern_age=detect(c,h,l,cache.get('open'),e10,e20)
    setup,entry,stop,target,risk,rr,entry_ok=entry_setups(c,h,l,e10,e20,monthly,yearly,high52,pattern,pattern_age)
    # Pullback and base setups have their own structural confirmation.
    # Keep stock-strength and entry gates separate for diagnostics.
    strength_only=strength.copy()
    # Strong near-entry names, never below EMA20 or low RS. These are
    # explicitly monitoring candidates, not executable recommendations.
    watch_strength=(rs>=80)&(mr>=-3)&(yr>=-25)&(off52<=15)&complete20&(held10>=15)&(held20>=18)&(e10>e20)&(dist>=0)&(dist<=10)&(dist10>=-2)&(dist10<=6)
    # Balanced entry evidence: relax past holding count, not present entry risk.
    recent_hold=(c>=e20).rolling(5,min_periods=5).sum().eq(5)
    balanced_entry=(rs>=85)&(mr>=0)&(yr>=-15)&(off52<=12)&complete20&(held10>=16)&(held20>=18)&(recent_hold|(one_reclaim&(held20==19)))&entry_ok
    # Stock quality is a hard gate, never compensated by sector scores.
    # No entry, stop, target, or risk/reward requirement.
    historical_hold=clean["held"]/clean["days"].replace(0,np.nan)
    stock_gates={
        "RS >=85":rs>=85,
        "Complete last 20 bars":complete20,
        "EMA20 held >=18/20":held20>=18,
        "Close >= EMA20":c>=e20,
        "EMA10 > EMA20":e10>e20,
        "EMA20 nondeclining over 5D":e20>=e20.shift(5),
        "Close >= EMA200":c>=e200,
        "Within 15% above EMA20":dist<=15,
        "Within 15% of 52W high":off52<=15,
        "Monthly R1 distance >= -5%":mr>=-5,
        "Yearly R1 distance >= -15%":yr>=-15,
        "Positive stock 5D return":r5>0,
        "Clean Runner >=65":clean["score"]>=65,
        "Historical EMA20 holding >=85%":historical_hold>=.85,
        "EMA20 breakdowns <=5 per 100 exposed sessions":clean["rate"]<=5,
        "Completed clean-run trials >=4":clean["samples"]>=4}
    discovery_stock=next(iter(stock_gates.values())).copy()
    for gate in stock_gates.values():discovery_stock &= gate
    # Small sidecar for the most recent 10 cached sessions. Every eligible
    # stock is included even when it cannot enter the recommendation rows.
    audit_indices=list(range(max(0,n-10),n))
    audits={dates[t]:[] for t in audit_indices}
    def av(x):
        return round(float(x),4) if np.isfinite(x) else None
    def audit_stock(t,j):
        return dict(symbol=names[j],sector=mapping[names[j]],rs=av(rs.iat[t,j]),
                    price=av(c.iat[t,j]),clean=av(clean["score"].iat[t,j]),
                    historyHold=av(historical_hold.iat[t,j]*100),
                    breakRate=av(clean["rate"].iat[t,j]),breaks=av(clean["breaks"].iat[t,j]),
                    trials=av(clean["samples"].iat[t,j]),held20=av(held20.iat[t,j]),
                    stock5=av(r5.iat[t,j]),monthly=av(mr.iat[t,j]),yearly=av(yr.iat[t,j]),
                    distance=av(dist.iat[t,j]),offHigh=av(off52.iat[t,j]),
                    failures=[name for name,gate in stock_gates.items() if not bool(gate.iat[t,j])])
    for s in sorted(eligible-set(names)):
        if s not in mapping:continue
        for t in audit_indices:
            audits[dates[t]].append(dict(symbol=s,sector=mapping[s],failures=["No mapped cached price column"],sectorFailures=["Peer comparison unavailable"],passed=False))
    strength &= entry_ok
    # Prior 5-day peer move: >=3% and above 20 EMA. Exclude the candidate
    # from all peer counts, means and sector relative-strength estimates.
    signals=np.zeros((n,m),dtype=bool)
    watch=np.zeros((n,m),dtype=bool)
    independent=np.zeros((n,m),dtype=bool)
    emerging=np.zeros((n,m),dtype=bool)
    early_plan=np.zeros((n,m),dtype=bool)
    strict_sector=np.zeros((n,m),dtype=bool)
    discovery=np.zeros((n,m),dtype=np.uint8)
    discovery_scores={}
    metrics={}
    sector_details={}
    near_high=(off52<=5)&(off52>=-1e-8)&c.notna()
    high_valid=off52.notna()&c.notna()
    def peers(frame,ok):
        v=frame.where(ok)
        total=v.sum(axis=1)
        count=v.notna().sum(axis=1)
        return v.rsub(total,axis=0).where(v.notna(),np.nan),count
    for sec in sorted(set(mapping[s] for s in names)):
        members=[s for s in names if mapping[s]==sec]
        if len(members)<4:
            for t in audit_indices:
                for s in members:
                    row=audit_stock(t,names.index(s))
                    row.update(sectorFailures=["Fewer than 4 eligible sector members"],passed=False)
                    audits[dates[t]].append(row)
            continue
        cols=[names.index(s) for s in members]
        ov=old_valid[members];nv=now_valid[members]
        pn=ov.sum(axis=1).to_numpy()[:,None]-ov.to_numpy(dtype=int)
        nn=nv.sum(axis=1).to_numpy()[:,None]-nv.to_numpy(dtype=int)
        moved=old_moved[members].sum(axis=1).to_numpy()[:,None]-old_moved[members].to_numpy(dtype=int)
        healthy=now_healthy[members].sum(axis=1).to_numpy()[:,None]-now_healthy[members].to_numpy(dtype=int)
        def mean_ex_self(x,mask):
            z=x[members].where(mask);a=z.to_numpy(dtype=float)
            ct=np.isfinite(a).sum(axis=1)[:,None]-np.isfinite(a)
            sm=np.nansum(a,axis=1)[:,None]-np.nan_to_num(a,nan=0)
            return np.divide(sm,ct,out=np.full_like(a,np.nan),where=ct>0)
        pm=mean_ex_self(old5,ov);cm=mean_ex_self(r5,nv)
        sr=mean_ex_self(rs,nv)
        frac=np.divide(moved,pn,out=np.zeros_like(pm),where=pn>0)
        health=np.divide(healthy,nn,out=np.zeros_like(pm),where=nn>0)
        stock=r5[members].to_numpy()
        gap=pm-stock
        vdist=dist[members].to_numpy()
        ir=intent[members].to_numpy()
        stock_rs=rs[members].to_numpy()
        rsi_now=rsi[members].to_numpy()
        required=max(3,int(np.ceil((len(members)-1)*.6)))
        # Use the same observed peers across three dates for momentum comparison.
        # Median excludes the candidate and is robust to a single extreme mover.
        comparable=(nv&ov&old_valid[members].shift(1,fill_value=False))
        current=r5[members].where(comparable).to_numpy(dtype=float)
        previous=old5[members].where(comparable).to_numpy(dtype=float)
        earlier=old5[members].shift(1).where(comparable).to_numpy(dtype=float)
        coverage=comparable.sum(axis=1).to_numpy()[:,None]-comparable.to_numpy(dtype=int)
        def median_ex_self(a):
            import warnings
            out=np.full_like(a,np.nan)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore",RuntimeWarning)
                for k in range(a.shape[1]):
                    out[:,k]=np.nanmedian(np.delete(a,k,axis=1),axis=1)
            return out
        med=median_ex_self(current);prevmed=median_ex_self(previous);med2=median_ex_self(earlier)
        nh=near_high[members].sum(axis=1).to_numpy()[:,None]-near_high[members].to_numpy(dtype=int)
        hc=high_valid[members].sum(axis=1).to_numpy()[:,None]-high_valid[members].to_numpy(dtype=int)
        improving=(med>=prevmed)&(prevmed>=med2)&(med>med2)
        broad_highs=(hc>=required)&(nh>=2)&(nh>=.15*hc)
        peer_ok=(pn>=required)&(nn>=required)&(coverage>=required)&(moved>=2)&(frac>=.3)&(health>=.6)&(pm>=2)&(cm>=1)&(sr>=60)&(med>0)&(prevmed>0)&improving&broad_highs
        for k,j in enumerate(cols):
            sector_details[j]=(nn[:,k],coverage[:,k],med[:,k],prevmed[:,k],med2[:,k],nh[:,k],hc[:,k],required)

        strict_sector[:,cols]=peer_ok
        match=peer_ok&strength[members].to_numpy()&(regime[:,None]!="Unknown")
        # Awaiting entry is reserved for fully confirmed sectors.
        watch[:,cols]=peer_ok&watch_strength[members].to_numpy()&~match&(regime[:,None]!="Unknown")
        # Exceptional individual strength without sector confirmation is a
        # separate observation, never a rotation recommendation or modeled trade.
        observed=(pn>=required)&(nn>=required)&np.isfinite(sr)&np.isfinite(pm)&np.isfinite(cm)&np.isfinite(r5[members].to_numpy())
        # Earlier rotation: meaningful breadth, positive typical peer return,
        # and improvement versus two sessions ago, without insisting on three
        # consecutive monotonic readings or a fully developed high cluster.
        emerging_ok=observed&(coverage>=required)&(moved>=2)&(frac>=.20)&(health>=.55)&(sr>=55)&(cm>0)&(med>0)&(med>med2)
        emerging[:,cols]=~peer_ok&emerging_ok&watch_strength[members].to_numpy()&(regime[:,None]!="Unknown")
        early_plan[:,cols]=emerging[:,cols]&balanced_entry[members].to_numpy()
        independent[:,cols]=~peer_ok&~emerging[:,cols]&observed&watch_strength[members].to_numpy()&(stock_rs>=90)&(regime[:,None]!="Unknown")
        # Early rotation must show renewed typical peer momentum, not merely
        # a large population of movers from a rally that is fading.
        dstock=discovery_stock[members].to_numpy()
        adequate=observed&(coverage>=required)&np.isfinite(med)&np.isfinite(med2)
        sector_gates={
            "Adequate peer observations":observed,
            "Comparable peer coverage":coverage>=required,
            "Finite current and earlier peer medians":np.isfinite(med)&np.isfinite(med2),
            "At least 2 prior movers":moved>=2,
            "Prior mover participation >=10%":frac>=.10,
            "Peer EMA20 health >=55%":health>=.55,
            "Mean peer RS >=55":sr>=55,
            "Positive mean peer 5D":cm>0,
            "Positive median peer 5D":med>0,
            "Median peer 5D improving vs yesterday":med>prevmed,
            "Stock 5D >= peer mean":stock>=cm,
            "Stock 5D >= peer median":stock>=med}
        rotation_interest=adequate&(moved>=2)&(frac>=.10)&(health>=.55)&(sr>=55)&(cm>0)&(med>0)&(med>prevmed)
        participating=(stock>=cm)&(stock>=med)
        dsector=dstock&participating&rotation_interest&(regime[:,None]!="Unknown")
        dind=dstock&adequate&(stock_rs>=90)&participating&~rotation_interest&(regime[:,None]!="Unknown")
        discovery[:,cols]=np.where(dsector,np.where(peer_ok,3,2),np.where(dind,1,0))
        dc=clean["score"][members].to_numpy(dtype=float)
        # Cleanliness and individual leadership outweigh sector popularity.
        # Recent outperformance uses percentage-point edge, capped at 5.
        edge=np.clip(stock-np.maximum(cm,med),0,5)*20
        ds=.30*stock_rs+.30*dc+.10*np.clip(frac/.30,0,1)*100+.05*health*100+.05*sr+.10*held20[members].to_numpy()*5+.10*edge
        for k,j in enumerate(cols):
            discovery_scores[j]=ds[:,k]
            for t in audit_indices:
                row=audit_stock(t,j)
                failures=[name for name,gate in sector_gates.items() if not bool(gate[t,k])]
                if regime[t]=="Unknown":failures.append("Market breadth unknown")
                row.update(moved=int(moved[t,k]),peers=int(pn[t,k]),health=av(health[t,k]*100),
                           peerRS=av(sr[t,k]),peerMean=av(cm[t,k]),peerMedian=av(med[t,k]),
                           prevMedian=av(prevmed[t,k]),earlierMedian=av(med2[t,k]),
                           sectorFailures=failures,passed=bool(dsector[t,k]),score=av(ds[t,k]))
                audits[dates[t]].append(row)
        # No reward for lagging peers. High RS, pivots, near highs and trend
        # persistence are 80% of quality. Sector confirmation and intent 20%.
        yr_now=yr[members].to_numpy()
        near=off52[members].to_numpy();hold10=held10[members].to_numpy()
        fresh=fresh_month[members].to_numpy(dtype=float)
        score=25*np.clip(stock_rs/100,0,1)+10*(.7+.3*fresh)+10*np.clip((yr_now+15)/15,0,1)+15*np.clip(1-near/10,0,1)+20*(.5+.5*hold10/20)+5*np.clip(frac,0,1)+5*np.clip(health,0,1)+5*np.clip(sr/100,0,1)+5*np.clip(ir/3,0,1)
        # Preserve strong-stock universe; favor smaller actual stop distance,
        # nearest EMA10 and better room to the known resistance.
        er=rr[members].to_numpy();rk=risk[members].to_numpy()
        entry_quality=50*np.clip(np.nan_to_num(er,nan=0,posinf=0,neginf=0)/4,0,1)+30*np.clip(1-np.nan_to_num(rk,nan=4,posinf=4,neginf=4)/4,0,1)+20*np.clip(1-np.abs(dist10[members].to_numpy())/3,0,1)
        score=.7*score+.3*entry_quality
        signals[:,cols]=match
        for k,j in enumerate(cols):
            metrics[j]=(pn[:,k],moved[:,k],health[:,k],pm[:,k],cm[:,k],sr[:,k],gap[:,k],score[:,k])
    arr=c.to_numpy(dtype=float)
    # Each historical setup is counted once per stock per 10-session cooldown.
    # Record only completed, fully observed next-close entry + 10-close paths.
    events=defaultdict(list)
    last=np.full(m,-COOLDOWN-1,dtype=int)
    for t in range(252,n):
        for j in np.flatnonzero(signals[t]):
            if t-last[j]<COOLDOWN:continue
            last[j]=t
            if t+MATURITY>=n:continue
            fill=arr[t+1,j];path=arr[t+2:t+MATURITY+1,j]
            plan_entry=float(entry.iat[t,j]);plan_stop=float(stop.iat[t,j]);plan_target=float(target.iat[t,j])
            if len(path)!=HORIZON or not np.isfinite(fill) or fill<=plan_stop or not np.isfinite(path).all():continue
            if setup.iat[t,j]>=3 and fill<plan_entry:continue
            # Only study next-close fills still inside the planned R/R and risk gates.
            actual_risk=fill-plan_stop
            if (plan_target-fill)/actual_risk<2 or not .005<=actual_risk/fill<=.03:continue
            ema_path=e20.iloc[t+2:t+MATURITY+1,j].to_numpy(dtype=float)
            if fill<e20.iat[t+1,j] or not np.isfinite(ema_path).all():continue
            # Close-based exit below the contemporaneous EMA20 OR fixed
            # structural stop. Exit wins ties; no assumed intraday execution.
            hit=np.flatnonzero(path>=plan_target)
            stopped=np.flatnonzero((path<=plan_stop)|(path<ema_path))
            win=bool(len(hit) and (not len(stopped) or hit[0]<stopped[0]))
            events[t+MATURITY].append((t,j,mapping[names[j]],str(regime[t]),int(win)))
    # Rolling mature evidence. Pooled / sector / stock, same breadth regime.
    queues=defaultdict(deque)
    wins=defaultdict(int)
    def keys(j,sec,reg):return (("market",reg),("sector",sec,reg),("stock",j,reg))
    def history(key,t):
        q=queues[key]
        while q and q[0][0]<t-MATURITY-LOOKBACK+1:
            _,w=q.popleft();wins[key]-=w
        return [len(q),wins[key]]
    snapshots={}
    def number(x,digits=2):
        return round(float(x),digits) if np.isfinite(x) else None
    for t in range(252,n):
        for sig,j,sec,reg,w in events.get(t,[]):
            for k in keys(j,sec,reg):
                queues[k].append((sig,w));wins[k]+=w
        if t<max(252,n-750):continue
        rows=[]
        reg=str(regime[t])
        for j in np.flatnonzero(signals[t]|watch[t]|emerging[t]|independent[t]|(discovery[t]>0)):
            s=names[j];sec=mapping[s]
            ready=bool(signals[t,j])
            blockers=[]
            nn,coverage,med,prevmed,med2,nh,hc,required=sector_details[j]
            pn,moved,health,pm,cm,sr,gap,score=metrics[j]
            sector_fail=[]
            if pn[t]<required or nn[t]<required or coverage[t]<required or hc[t]<required:sector_fail.append("Insufficient comparable peer coverage")
            if moved[t]<2 or moved[t]<.3*pn[t]:sector_fail.append("Less than 30% of peers moved")
            if health[t]<.6:sector_fail.append("Fewer than 60% of peers above EMA20")
            if pm[t]<2 or cm[t]<1:sector_fail.append("Mean peer returns below confirmation thresholds")
            if sr[t]<60:sector_fail.append("Mean peer RS below 60")
            if not (med[t]>0 and prevmed[t]>0):sector_fail.append("Median peer return not positive on both sessions")
            if not (med[t]>=prevmed[t]>=med2[t] and med[t]>med2[t]):sector_fail.append("Median momentum not improving across three sessions")
            if nh[t]<2 or nh[t]<.15*hc[t]:sector_fail.append("Too few peers near 52-week highs")
            if not strict_sector[t,j]:blockers.extend(sector_fail or ["Sector confirmation incomplete"])
            if mr.iat[t,j]<0:blockers.append("Wait for monthly R1 breakout")
            if yr.iat[t,j]<-15:blockers.append("More than 15% below yearly R1")
            if off52.iat[t,j]>10:blockers.append("More than 10% below 52-week high")
            if held10.iat[t,j]<18:blockers.append("10 EMA holding below 18/20")
            if not hold20_ok.iat[t,j]:blockers.append("20 EMA holding below 20/20 without qualifying one-day reclaim")
            if dist10.iat[t,j]<0:blockers.append("Wait for 10 EMA reclaim")
            elif dist10.iat[t,j]>2.5:blockers.append("Wait for retracement toward 10 EMA")
            if dist.iat[t,j]>6:blockers.append("Extended above 20 EMA")
            if not (e10.iat[t,j]>e10.iat[t-5,j] and e20.iat[t,j]>=e20.iat[t-5,j]):blockers.append("EMA slopes not yet confirmed")
            if setup.iat[t,j]==0:blockers.append("Wait for pullback confirmation or tight base")
            if setup.iat[t,j]>0:
                if not np.isfinite(rr.iat[t,j]):blockers.append("No measurable overhead target; price-discovery watch")
                elif rr.iat[t,j]<2:blockers.append("Reward/risk below 2:1 at reference entry")
                if not .5<=risk.iat[t,j]<=3:blockers.append("Structural stop risk outside 0.5–3%")
                if entry.iat[t,j]>e10.iat[t,j]*1.025 or entry.iat[t,j]>e20.iat[t,j]*1.06:blockers.append("Trigger would be extended from EMA")
            else:blockers.append("Entry risk/reward not measurable until a setup forms")
            if not ready and not blockers:blockers.append("Strict strength/entry confirmation incomplete")
            pn,moved,health,pm,cm,sr,gap,score=metrics[j]
            evidence=[history(k,t) for k in keys(j,sec,reg)]
            # Store peers by name for explainability, using only prior-day move.
            peer_names=[x for x in names if x!=s and mapping[x]==sec and bool(old_moved.at[c.index[t],x])]
            peer_names.sort(key=lambda x:float(old5.at[c.index[t],x]),reverse=True)
            tags=[]
            for flag,label in [(rsi_cross,"RSI cross"),(reclaim,"10E reclaim"),(reclaim20,"20E reclaim"),(break3,"3D breakout"),(rising,"Rising RSI"),(fresh_month,"Fresh monthly R1 break")]:
                if bool(flag.iat[t,j]):tags.append(label)
            row={"symbol":s,"sector":sec,"state":"ready" if ready else "emerging" if emerging[t,j] else "independent" if independent[t,j] else "watch" if watch[t,j] else "discovery","discoveryTier":int(discovery[t,j]),"discoveryScore":number(discovery_scores[j][t],4),"earlyPlan":bool(early_plan[t,j]),"sectorConfirmed":bool(strict_sector[t,j]),"sectorChecks":{"required":required,"comparable":int(coverage[t]),"median":number(med[t]),"previousMedian":number(prevmed[t]),"earlierMedian":number(med2[t]),"nearHigh":int(nh[t]),"highCoverage":int(hc[t]),"failures":sector_fail},"pattern":{0:"",1:"Humble",2:"Ziddi"}[int(pattern.iat[t,j])],"patternAge":int(pattern_age.iat[t,j]),"reclaim20":bool(one_reclaim.iat[t,j]),"priorClose":number(c.iat[t-1,j]),"priorEMA20":number(e20.iat[t-1,j]),"blockers":blockers,"score":round(float(score[t]),1),"rs":round(float(rs.iat[t,j]),1),
                "price":round(float(c.iat[t,j]),2),"moved":int(moved[t]),"peers":int(pn[t]),"health":round(float(health[t]*100),1),
                "peer5":round(float(pm[t]),2),"sector5":round(float(cm[t]),2),"sectorRS":round(float(sr[t]),1),
                "stock5":round(float(r5.iat[t,j]),2),"gap":round(float(gap[t]),2),"distance":round(float(dist.iat[t,j]),2),
                "monthlyR1":round(float(monthly.iat[t,j]),2),"yearlyR1":round(float(yearly.iat[t,j]),2),
                "vsMonth":round(float(mr.iat[t,j]),2),"vsYear":round(float(yr.iat[t,j]),2),"high52":round(float(high52.iat[t,j]),2),"offHigh":round(float(off52.iat[t,j]),2),
                "held10":int(held10.iat[t,j]),"held20":int(held20.iat[t,j]),"dist10":round(float(dist10.iat[t,j]),2),"freshMonth":bool(fresh_month.iat[t,j]),
                "entryType":{0:"Await entry confirmation",1:"10 EMA pullback",2:"Breakout retest",3:"Tight base / pending breakout",4:"Humble / pending breakout",5:"Ziddi / pending breakout",6:"20 EMA reclaim / pending re-entry"}[int(setup.iat[t,j])],
                "entry":number(entry.iat[t,j]) if setup.iat[t,j]>0 else None,"stop":number(stop.iat[t,j]) if setup.iat[t,j]>0 else None,"target":number(target.iat[t,j]) if setup.iat[t,j]>0 else None,
                "riskPct":number(risk.iat[t,j]) if setup.iat[t,j]>0 else None,"rr":number(rr.iat[t,j]) if setup.iat[t,j]>0 else None,
                "ema10":round(float(e10.iat[t,j]),2),"ema20":round(float(e20.iat[t,j]),2),
                "tags":tags,"leaders":[[x,round(float(old5.at[c.index[t],x]),2)] for x in peer_names],
                "cleanRunner":{k:number(v.iat[t,j],1) for k,v in clean.items()},
                "history":evidence,"trigger":round(float(h.iat[t,j]),2),"low":round(float(l.iat[t,j]),2)}
            rows.append(row)
        rows.sort(key=lambda r:(-r["score"],-r["rs"],r["symbol"]))
        snapshots[dates[t]]={"regime":reg,"rows":rows,"counts":{
            "eligibleWithPrices":int(c.iloc[t].notna().sum()),
            "rs80":int((rs.iloc[t]>=80).sum()),
            "strength":int(strength_only.iloc[t].sum()),
            "sectorStrength":int((strength_only.iloc[t].to_numpy()&strict_sector[t]).sum()),
            "ready":int(signals[t].sum()),"watch":int(watch[t].sum()),"independent":int(independent[t].sum()),"emerging":int(emerging[t].sum()),"earlyPlan":int(early_plan[t].sum()),"discovery":int((discovery[t]>=2).sum()),"discoveryIndependent":int((discovery[t]==1).sum())}}
    return {"version":9,"discoveryVersion":2,"discoveryAudit":audits,"pattern_open_available":isinstance(cache.get("open"),pd.DataFrame),"asof":asof,"eligible":sorted(eligible),"latest":dates[-1],"dates":snapshots,
            "horizon":HORIZON,"maturity":MATURITY,"lookback":LOOKBACK,"min_rr":2,"max_risk_pct":3}

def write_radar(cache,mapping,path="sector_catchup_data.js"):
    names,asof=read_eligible()
    print("Building strength-first sector rotation and matching prior completed outcomes...",flush=True)
    result=build(cache,mapping,set(names),asof)
    tmp=path+".tmp"
    with open(tmp,"w",encoding="utf-8") as f:
        f.write("window.SECTOR_CATCHUP_DATA="+json.dumps(result,separators=(",",":"),allow_nan=False)+";")
    os.replace(tmp,path)
    print("Sector Catch-Up:",len(result["dates"]),"sessions; latest filter funnel:",result["dates"].get(result["latest"],{}).get("counts",{}),flush=True)

if __name__=="__main__":
    mapping=pd.read_csv("sectors.csv")
    mapping["Symbol"]=mapping["Symbol"].str.strip().str.upper()
    mapping["Sector"]=mapping["Sector"].str.strip()
    cache=pd.read_pickle("prices_hlc.pkl")
    write_radar(cache,mapping.set_index("Symbol")["Sector"].to_dict())
    try:
        from recommendation_journal import update as update_journal
        update_journal(cache)
    except Exception as exc:
        print("Recommendation journal update failed; existing archive retained:",exc)
