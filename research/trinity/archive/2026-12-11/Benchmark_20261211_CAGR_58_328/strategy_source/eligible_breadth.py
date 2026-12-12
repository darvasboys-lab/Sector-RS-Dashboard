"""Breadth for the current eligible universe, calculated locally from cached prices."""
import json
import os
from pathlib import Path
import numpy as np
import pandas as pd

def read_eligible(path="eligibility_data.js"):
    prefix="window.ELIGIBILITY_DATA="
    s=Path(path).read_text(encoding="utf-8-sig").strip()
    if not s.startswith(prefix):
        raise ValueError("Invalid eligibility_data.js")
    raw=json.loads(s[len(prefix):].rstrip(";"))
    if raw.get("version")!=1 or len(raw.get("sessions",[]))!=20:
        raise ValueError("Complete eligibility history required")
    names=sorted(s for s,(cap,hits) in raw["items"].items()
                 if isinstance(cap,(int,float)) and np.isfinite(cap) and cap>=3000
                 and isinstance(hits,int) and 0<=hits<=2)
    if not names:
        raise ValueError("No eligible stocks")
    return names,raw["asof"]

def calculate(close,names):
    close=close.sort_index().loc[:,close.columns.intersection(names)]
    close=close.where(np.isfinite(close)&(close>0))
    if not close.index.is_unique or not close.columns.is_unique or not close.shape[1]:
        raise ValueError("No usable eligible price history or duplicate index")
    emas=[close.ewm(span=n,adjust=False,min_periods=n).mean() for n in (10,20,50,200)]
    # Common denominator for all four EMA metrics; missing or insufficient history excluded.
    valid=close.notna()&emas[-1].notna()
    count=valid.sum(axis=1)
    pct=pd.DataFrame({n:((close>ema)&valid).sum(axis=1)/count.replace(0,np.nan)*100
                      for n,ema in zip((10,20,50,200),emas)})
    score=pct.mean(axis=1)
    delta=score-score.shift(5)
    rows={}
    for i,d in enumerate(close.index):
        if count.iloc[i]==0:continue
        rows[d.strftime("%Y-%m-%d")]=[round(float(score.iloc[i]),4),
            round(float(delta.iloc[i]),4) if pd.notna(delta.iloc[i]) else None,
            *[round(float(v),4) for v in pct.iloc[i]],int(count.iloc[i])]
    return rows

def write_breadth(close,path="eligible_breadth_data.js"):
    names,asof=read_eligible()
    rows=calculate(close,names)
    data={"version":1,"asof":asof,"symbols":names,"latest_cache_date":close.index.max().strftime("%Y-%m-%d"),"rows":rows}
    tmp=path+".tmp"
    with open(tmp,"w",encoding="utf-8") as f:
        f.write("window.ELIGIBLE_BREADTH_DATA="+json.dumps(data,separators=(",",":"),allow_nan=False)+";")
    os.replace(tmp,path)
    latest=data["latest_cache_date"]
    print("Eligible breadth:",len(names),"eligible; latest denominator",rows.get(latest,[None]*7)[6],";",latest,flush=True)
    return data

if __name__=="__main__":
    write_breadth(pd.read_pickle("prices_hlc.pkl")["close"])
