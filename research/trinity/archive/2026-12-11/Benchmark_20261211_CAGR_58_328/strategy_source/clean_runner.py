"""Trailing, causal EMA20 behaviour and non-overlapping clean-run trials."""
import numpy as np
import pandas as pd

WINDOW=252
HORIZON=20

def profile(c,e10,e20):
    a=c.to_numpy(dtype=float); b=e20.to_numpy(dtype=float); fast=e10.to_numpy(dtype=float)
    n,m=a.shape
    valid=np.isfinite(a)&np.isfinite(b)&(a>0)&(b>0)
    above=valid&(a>=b)
    pair=valid.copy();pair[0]=False;pair[1:] &= above[:-1]
    breaks=pair&~above
    trials=np.zeros((n,m),dtype=np.uint8);wins=trials.copy();gains=np.zeros((n,m),dtype=np.float32)
    start=np.full(m,-1,dtype=int);entry=np.ones(m);peak=np.zeros(m);alive=np.zeros(m,dtype=bool);complete=alive.copy()
    for t in range(n):
        active=start>=0
        if active.any():
            complete[active] &= valid[t,active]
            alive[active] &= above[t,active]
            ix=active&alive&complete
            peak[ix]=np.maximum(peak[ix],a[t,ix]/entry[ix]-1)
            due=active&(t-start>=HORIZON)
            good=due&complete
            trials[t,good]=1;wins[t,good]=(peak[good]>=.10-1e-10);gains[t,good]=peak[good]*100
            start[due]=-1
        new=(start<0)&above[t]&(fast[t]>b[t])
        start[new]=t;entry[new]=a[t,new];peak[new]=0;alive[new]=True;complete[new]=True
    def rolling(x):
        return pd.DataFrame(x,index=c.index,columns=c.columns).rolling(WINDOW,min_periods=WINDOW).sum().shift(1)
    days=rolling(valid);held=rolling(above);opportunities=rolling(pair);count=rolling(breaks)
    samples=rolling(trials);success=rolling(wins);gain=rolling(gains)
    hold=held/days.replace(0,np.nan)*100
    rate=count/opportunities.replace(0,np.nan)*100
    # Neutral prior for sparse clean-run trials; no score with thin exposure.
    clean_rate=(success+2)/(samples+4)*100
    raw=.25*hold+.35*100*np.exp(-rate/10)+.40*clean_rate
    confidence=(samples/4).clip(0,1)
    score=(50+confidence*(raw-50)).where((days>=180)&(opportunities>=60)&(samples>=1))
    return dict(score=score,days=days,held=held,breaks=count,rate=rate,samples=samples,wins=success,avgGain=gain/samples.replace(0,np.nan))
