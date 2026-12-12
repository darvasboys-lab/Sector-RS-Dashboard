"""Small independent macro data cache; no paid API or stock-universe download."""
import argparse
import json
import os
from pathlib import Path
import pandas as pd
import numpy as np

TICKERS={"usdInr":"INR=X","gold":"GC=F","silver":"SI=F","copper":"HG=F","brent":"BZ=F","vix":"^VIX","sp500":"^GSPC","dollar":"DX-Y.NYB"}
CACHE=Path("macro_prices.pkl")
OUTPUT=Path("macro_data.js")

def clean(s):
    s=pd.to_numeric(s,errors="coerce")
    s.index=pd.DatetimeIndex(s.index).tz_localize(None).normalize()
    return s[~s.index.duplicated(keep="last")].sort_index().where(lambda x:np.isfinite(x)&(x>0)).dropna()

def pack(series):
    out={}
    for key,s in series.items():
        if key not in TICKERS or not isinstance(s,pd.Series):continue
        s=clean(s);r5=s.pct_change(5,fill_method=None)*100;r20=s.pct_change(20,fill_method=None)*100
        out[key]={"ticker":TICKERS[key],"rows":[[d.strftime("%Y-%m-%d"),round(float(v),4),round(float(r5.loc[d]),2) if pd.notna(r5.loc[d]) else None,round(float(r20.loc[d]),2) if pd.notna(r20.loc[d]) else None] for d,v in s.items()]}
    return {"version":1,"series":out}

def refresh(offline=False):
    stored=pd.read_pickle(CACHE) if CACHE.exists() else {}
    if not offline:
        import yfinance as yf
        for key,ticker in TICKERS.items():
            try:
                existing=stored.get(key,pd.Series(dtype=float))
                period="5y" if len(existing)<250 else "3mo"
                raw=yf.download(ticker,period=period,interval="1d",auto_adjust=False,progress=False,threads=False)
                col=raw["Close"]
                if isinstance(col,pd.DataFrame):col=col.iloc[:,0]
                new=clean(col)
                if new.empty:raise ValueError("empty download")
                stored[key]=clean(pd.concat([existing,new]))
                print(key,stored[key].index[-1].date(),flush=True)
            except Exception as exc:
                print(key,"unavailable; preserving cache:",exc,flush=True)
        if stored:
            pd.to_pickle(stored,str(CACHE)+".tmp");os.replace(str(CACHE)+".tmp",CACHE)
    data=pack(stored)
    tmp=str(OUTPUT)+".tmp"
    with open(tmp,"w",encoding="utf8") as f:f.write("window.MACRO_DATA="+json.dumps(data,separators=(",",":"),allow_nan=False)+";")
    os.replace(tmp,OUTPUT)
    print("Macro series available:",len(data["series"]),"of",len(TICKERS),flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--offline",action="store_true");args=parser.parse_args();refresh(args.offline)
