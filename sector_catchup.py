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
    final=c.groupby(periods).nth(-1)
    final.index=periods[~periods.duplicated(keep="last")]
    final=final.reindex(ch.index)
    valid=count.ge(total*.8,axis=0)&final.notna()
    r1=(2*(hi+lo+ch)/3-lo).where(valid)
    r1.iloc[0]=np.nan
    previous=r1.reindex(periods-1)
    previous.index=c.index
    return previous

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
    strength=(rs>=80)&(mr>=0)&(yr>=-15)&(off52>=-1e-8)&(off52<=10)&complete20&(held10>=18)&(held20==20)&(e10>e20)&(c>=e10)&(dist>=0)&(dist<=8)&(dist10<=5)
    # Prefer recent confirmation, not a compulsory RSI crossover on the exact day.
    intent=intent+fresh_month.astype(np.uint8)
    # Prior 5-day peer move: >=3% and above 20 EMA. Exclude the candidate
    # from all peer counts, means and sector relative-strength estimates.
    signals=np.zeros((n,m),dtype=bool)
    metrics={}
    def peers(frame,ok):
        v=frame.where(ok)
        total=v.sum(axis=1)
        count=v.notna().sum(axis=1)
        return v.rsub(total,axis=0).where(v.notna(),np.nan),count
    for sec in sorted(set(mapping[s] for s in names)):
        members=[s for s in names if mapping[s]==sec]
        if len(members)<4:continue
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
        rr=rs[members].to_numpy()
        rsi_now=rsi[members].to_numpy()
        required=max(3,int(np.ceil((len(members)-1)*.6)))
        # Mandatory strong-stock universe FIRST; peer movement only ranks survivors.
        match=(pn>=required)&(nn>=required)&(moved>=2)&(frac>=.3)&(health>=.6)&(pm>=2)&(cm>=1)&(sr>=60)&strength[members].to_numpy()&(ir>=1)
        match &= (regime[:,None]!="Unknown")
        # No reward for lagging peers. High RS, pivots, near highs and trend
        # persistence are 80% of quality. Sector confirmation and intent 20%.
        yr_now=yr[members].to_numpy()
        near=off52[members].to_numpy();hold10=held10[members].to_numpy()
        fresh=fresh_month[members].to_numpy(dtype=float)
        score=25*np.clip(rr/100,0,1)+10*(.7+.3*fresh)+10*np.clip((yr_now+15)/15,0,1)+15*np.clip(1-near/10,0,1)+20*(.5+.5*hold10/20)+5*np.clip(frac,0,1)+5*np.clip(health,0,1)+5*np.clip(sr/100,0,1)+5*np.clip(ir/3,0,1)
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
            entry=arr[t+1,j];path=arr[t+2:t+MATURITY+1,j]
            if len(path)!=HORIZON or not np.isfinite(entry) or entry<=0 or not np.isfinite(path).all():continue
            ret=path/entry-1
            hit=np.flatnonzero(ret>=TARGET);stop=np.flatnonzero(ret<=-ADVERSE)
            win=bool(len(hit) and (not len(stop) or hit[0]<stop[0]))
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
    for t in range(252,n):
        for sig,j,sec,reg,w in events.get(t,[]):
            for k in keys(j,sec,reg):
                queues[k].append((sig,w));wins[k]+=w
        if t<max(252,n-750):continue
        rows=[]
        reg=str(regime[t])
        for j in np.flatnonzero(signals[t]):
            s=names[j];sec=mapping[s]
            pn,moved,health,pm,cm,sr,gap,score=metrics[j]
            evidence=[history(k,t) for k in keys(j,sec,reg)]
            # Store peers by name for explainability, using only prior-day move.
            peer_names=[x for x in names if x!=s and mapping[x]==sec and bool(old_moved.at[c.index[t],x])]
            peer_names.sort(key=lambda x:float(old5.at[c.index[t],x]),reverse=True)
            tags=[]
            for flag,label in [(rsi_cross,"RSI cross"),(reclaim,"10E reclaim"),(reclaim20,"20E reclaim"),(break3,"3D breakout"),(rising,"Rising RSI"),(fresh_month,"Fresh monthly R1 break")]:
                if bool(flag.iat[t,j]):tags.append(label)
            row={"symbol":s,"sector":sec,"score":round(float(score[t]),1),"rs":round(float(rs.iat[t,j]),1),
                "price":round(float(c.iat[t,j]),2),"moved":int(moved[t]),"peers":int(pn[t]),"health":round(float(health[t]*100),1),
                "peer5":round(float(pm[t]),2),"sector5":round(float(cm[t]),2),"sectorRS":round(float(sr[t]),1),
                "stock5":round(float(r5.iat[t,j]),2),"gap":round(float(gap[t]),2),"distance":round(float(dist.iat[t,j]),2),
                "monthlyR1":round(float(monthly.iat[t,j]),2),"yearlyR1":round(float(yearly.iat[t,j]),2),
                "vsMonth":round(float(mr.iat[t,j]),2),"vsYear":round(float(yr.iat[t,j]),2),"high52":round(float(high52.iat[t,j]),2),"offHigh":round(float(off52.iat[t,j]),2),
                "held10":int(held10.iat[t,j]),"held20":int(held20.iat[t,j]),"dist10":round(float(dist10.iat[t,j]),2),"freshMonth":bool(fresh_month.iat[t,j]),
                "tags":tags,"leaders":[[x,round(float(old5.at[c.index[t],x]),2)] for x in peer_names],
                "history":evidence,"trigger":round(float(h.iat[t,j]),2),"low":round(float(l.iat[t,j]),2)}
            rows.append(row)
        rows.sort(key=lambda r:(-r["score"],-r["rs"],r["symbol"]))
        snapshots[dates[t]]={"regime":reg,"rows":rows}
    return {"version":2,"asof":asof,"eligible":sorted(eligible),"latest":dates[-1],"dates":snapshots,
            "horizon":HORIZON,"maturity":MATURITY,"lookback":LOOKBACK,"target":TARGET,"adverse":ADVERSE}

def write_radar(cache,mapping,path="sector_catchup_data.js"):
    names,asof=read_eligible()
    print("Building strength-first sector rotation and matching prior completed outcomes...",flush=True)
    result=build(cache,mapping,set(names),asof)
    tmp=path+".tmp"
    with open(tmp,"w",encoding="utf-8") as f:
        f.write("window.SECTOR_CATCHUP_DATA="+json.dumps(result,separators=(",",":"),allow_nan=False)+";")
    os.replace(tmp,path)
    print("Sector Catch-Up:",len(result["dates"]),"sessions;",len(result["dates"].get(result["latest"],{}).get("rows",[])),"latest candidates.",flush=True)

if __name__=="__main__":
    mapping=pd.read_csv("sectors.csv")
    mapping["Symbol"]=mapping["Symbol"].str.strip().str.upper()
    mapping["Sector"]=mapping["Sector"].str.strip()
    write_radar(pd.read_pickle("prices_hlc.pkl"),mapping.set_index("Symbol")["Sector"].to_dict())
