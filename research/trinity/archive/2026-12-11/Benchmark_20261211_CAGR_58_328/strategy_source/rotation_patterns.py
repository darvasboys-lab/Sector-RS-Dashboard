"""Humble and Ziddi: causal price-action rules based on genuine cached OHLC."""
import numpy as np
import pandas as pd

def detect(c,h,l,o,e10,e20):
    empty=lambda:pd.DataFrame(0,index=c.index,columns=c.columns,dtype="uint8")
    kind=empty();age=empty()
    if not isinstance(o,pd.DataFrame):return kind,age
    o=o.reindex_like(c)
    valid=o.notna()&np.isfinite(o)&(o>0)&(o>=l)&(o<=h)&c.notna()
    body=(c-o).abs().where(valid)
    span=(h-l).where(valid)
    baseline=body.shift(1).rolling(10,min_periods=8).median()
    prior=h.shift(1).rolling(20,min_periods=20).max()
    impulse=valid&(c>o)&(c>prior)&(body/c>=.015)&(body>=1.5*baseline)&(body>=.60*span)&(c>=h-.25*span)
    d10=(c/e10-1)*100
    # Scan most recent qualifying impulse first; require 2–6 subsequent
    # genuine contracted OHLC candles, holding EMA20 on every close.
    for k in range(2,7):
        ic=c.shift(k);io=o.shift(k);ih=h.shift(k);il=l.shift(k)
        ir=span.shift(k);ib=body.shift(k)
        band=h.rolling(k,min_periods=k).max()-l.rolling(k,min_periods=k).min()
        small=(span.rolling(k,min_periods=k).max()<=.65*ir)&(body.rolling(k,min_periods=k).max()<=.55*ib)
        complete=valid.rolling(k,min_periods=k).sum().eq(k)
        hold=(c>=e20).rolling(k,min_periods=k).sum().eq(k)
        support=l.rolling(k,min_periods=k).min()>=io+.45*(ic-io)
        common=impulse.shift(k,fill_value=False)&small&complete&hold&support&(e10>e20)&(e10>=e10.shift(k))&(kind==0)
        change=c/ic-1
        down=(c<c.shift(1)).rolling(k,min_periods=k).sum()>=max(1,k//2)
        humble=common&(change<=-.004)&down&(d10>=-1)&(d10<=1.5)&(l<=e10*1.01)
        # Sideways high-level compression: price stays near impulse close,
        # EMA10 rises toward price, and close-to-EMA gap contracts.
        ziddi=common&~humble&(change.abs()<=.012)&(band/ic<=.03)&(e10>e10.shift(k))&(d10<d10.shift(k))&(d10>=0)&(d10<=6)
        kind=kind.mask(humble,1).mask(ziddi,2)
        age=age.mask(humble|ziddi,k)
    return kind.astype("uint8"),age.astype("uint8")
