"""Provisional five-pillar price/volume features; not exact mentor definitions."""
import numpy as np
import pandas as pd

def features(c,h,l,e10,e20,e50,e200,rs,high52,volume=None):
    valid=c.notna()&h.notna()&l.notna()
    r=c.pct_change(fill_method=None)*100
    good=valid&c.shift(1).notna()
    span=h-l
    # Close-to-close thrust proxy (not upper circuit or a green candle claim).
    thrust=good&(r>=5)&(c>=l+.75*span)
    days=good.rolling(252,min_periods=252).sum().shift(1)
    count=thrust.rolling(252,min_periods=252).sum().shift(1)
    rate=(count/days.replace(0,np.nan)*100).where(days>=180)
    thrust_score=(rate*25).clip(0,100)
    low52=l.rolling(252,min_periods=252).min()
    cycle=((c-low52)/(high52-low52).replace(0,np.nan)*100).clip(0,100)
    width5=(h.rolling(5,min_periods=5).max()/l.rolling(5,min_periods=5).min()-1)*100
    width20=(h.shift(5).rolling(20,min_periods=20).max()/l.shift(5).rolling(20,min_periods=20).min()-1)*100
    compression=width5/width20.replace(0,np.nan)
    tcb=(width5<=5)&(compression<=.6)&(c>=e20)&(c/e10>=.99)&(c/e10<=1.025)&(e10>e20)&(rs>=80)
    vol_ratio=pd.DataFrame(np.nan,index=c.index,columns=c.columns)
    vol3=vol_ratio.copy()
    if isinstance(volume,pd.DataFrame):
        v=volume.reindex_like(c).where(lambda x:np.isfinite(x)&(x>0))
        median=v.shift(1).rolling(20,min_periods=15).median()
        vol_ratio=v/median.replace(0,np.nan)
        vol3=v.rolling(3,min_periods=3).mean()/v.shift(3).rolling(20,min_periods=15).median().replace(0,np.nan)
    prior=h.shift(1).rolling(20,min_periods=20).max()
    breakout=(c>prior)&(c.shift(1)<=prior.shift(1))&(rs>=80)&(c>=e20)&(c/high52>=.9)
    # Only evaluate fully observed 3-session paths. Success if +2% close
    # is reached before a close below EMA20. Publish at maturity, never earlier.
    samples=breakout.shift(3,fill_value=False)
    for k in (0,1,2):samples &= valid.shift(k,fill_value=False)&e20.shift(k).notna()
    base=c.shift(3)
    alive=pd.DataFrame(True,index=c.index,columns=c.columns)
    win=alive.copy()&False
    for k in (2,1,0):
        alive &= c.shift(k)>=e20.shift(k)
        win |= alive&(c.shift(k)>=base*1.02)
    win &= samples
    daily_n=samples.sum(axis=1)
    daily_w=win.sum(axis=1)
    market=pd.DataFrame({"trials5":daily_n.rolling(5,min_periods=5).sum(),"wins5":daily_w.rolling(5,min_periods=5).sum(),
                         "trialsToday":daily_n,"winsToday":daily_w})
    streak=[];run=0
    for n,w in zip(daily_n,daily_w):
        run=run+1 if n>=3 and w/n>=.6 else 0
        streak.append(run)
    market["streak"]=streak
    return {"thrustDays":count.where(days>=180),"thrustRate":rate,"thrustScore":thrust_score,
            "cycle":cycle,"aboveLong":(c>=e50)&(e50>=e200)&(e50>=e50.shift(20)),
            "width5":width5,"compression":compression,"tcb":tcb,
            "volRatio":vol_ratio,"vol3":vol3,"market":market}

def pack_stock(f,t,j,number):
    return {k:(bool(v.iat[t,j]) if k in ("aboveLong","tcb") else number(v.iat[t,j],2))
            for k,v in f.items() if k!="market"}
