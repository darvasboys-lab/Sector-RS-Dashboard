"""Exploratory independent-trade research from existing adjusted daily HLC cache."""
import json
import os
from pathlib import Path
import numpy as np
import pandas as pd

HOLD=20
MATURITY=22
COST=.003
STRATEGIES=["Resilient + tight base","10 EMA reclaim","Clean RSI50 cross","20 EMA cross","Darvas + strong sector","10 EMA rider + tight base"]
VARIANTS=[("Next close / candle low / 3R",False,"low",3),
          ("Breakout confirmed / candle low / 3R",True,"low",3),
          ("Next close / EMA20 / 3R",False,"ema",3),
          ("Next close / candle low / 2R",False,"low",2),
          ("Next close / candle low / 5R",False,"low",5),
          ("Next close / candle low / EMA20 trail",False,"low",0)]

def eligibility():
    prefix="window.ELIGIBILITY_DATA="
    s=Path("eligibility_data.js").read_text(encoding="utf-8-sig").strip()
    if not s.startswith(prefix): raise ValueError("Invalid eligibility data")
    d=json.loads(s[len(prefix):].rstrip(";"))
    if d.get("version")!=1 or len(d.get("sessions",[]))!=20: raise ValueError("Complete eligibility history required")
    return {s for s,(cap,hits) in d["items"].items() if isinstance(cap,(int,float)) and cap>=3000 and isinstance(hits,int) and 0<=hits<=2},d["asof"]

def simulate(c,h,l,e,i,j,variant):
    _,confirm,kind,target=variant
    ei=i+(2 if confirm else 1)
    entry=c[ei,j]
    stop=l[i,j] if kind=="low" else e[i,j]
    risk=entry-stop
    with np.errstate(divide="ignore",invalid="ignore"):
        active=np.isfinite(entry)&np.isfinite(stop)&(entry>0)&(stop>0)&(risk/entry>=.005)&(risk/entry<=.05)
    if confirm: active &= c[i+1,j]>h[i,j]
    xi=np.full(len(i),-1,dtype=int);xp=np.full(len(i),np.nan);trail=stop.copy()
    for k in range(1,HOLD+1):
        t=ei+k;p=c[t,j]
        active &= np.isfinite(p)&(p>0)
        if target==0:
            old=e[t-1,j]
            trail=np.where(np.isfinite(old),np.maximum(trail,old),trail)
        if k==HOLD:
            fill=active.copy();xi[fill]=t[fill];xp[fill]=p[fill]
        else:
            fill=active&((p<=trail)|((target>0)&(p>=entry+target*risk)))
            nxt=c[t+1,j];ok=fill&np.isfinite(nxt)&(nxt>0)
            xi[ok]=t[ok]+1;xp[ok]=nxt[ok]
        active &= ~fill
    with np.errstate(divide="ignore",invalid="ignore"):
        r=(xp-entry-COST*entry)/risk
        pct=(xp/entry-1-COST)*100
    return ei,entry,stop,xi,xp,r,pct

def build(cache,mapping,eligible,asof):
    close=cache["close"].sort_index()
    cols=[s for s in close.columns if s in mapping]
    close=close[cols].iloc[-1050:].where(lambda x:np.isfinite(x)&(x>0))
    high=cache["high"].reindex_like(close);low=cache["low"].reindex_like(close)
    valid=(high>=close)&(low<=close)&(low>0)&np.isfinite(high)&np.isfinite(low)
    close=close.where(valid);high=high.where(valid);low=low.where(valid)
    if len(close)<300:raise ValueError("At least 300 sessions required")
    dates=close.index.strftime("%Y-%m-%d").tolist()
    rank=sum(w*close.pct_change(n,fill_method=None) for n,w in ((63,.4),(126,.2),(189,.2),(252,.2))).rank(axis=1,pct=True)*100
    e10,e20,e50,e200=[close.ewm(span=n,adjust=False,min_periods=n).mean() for n in (10,20,50,200)]
    breadth=sum((close>x).sum(axis=1) for x in (e10,e20,e50,e200))/(4*close.notna().sum(axis=1).replace(0,np.nan))*100
    regime=np.select([breadth>=60,breadth>=45],["Strong","Selective"],default="Weak").tolist()
    ret=close.pct_change(fill_method=None)
    sectors={};above={}
    for sec in sorted(set(mapping[s] for s in cols)):
        members=[s for s in cols if mapping[s]==sec]
        sub=ret[members];idx=(1+sub.mean(axis=1).fillna(0)).cumprod()
        covered=sub.notna().sum(axis=1).rolling(3).min()>=max(2,int(np.ceil(len(members)*.5)))
        sectors[sec]=(idx.pct_change(3,fill_method=None)*100).where(covered)
        above[sec]=(idx>idx.ewm(span=20,adjust=False,min_periods=20).mean())&covered
    sector3=pd.DataFrame(sectors).reindex(columns=[mapping[s] for s in cols]);sector3.columns=cols
    strongsec=pd.DataFrame(above).reindex(columns=[mapping[s] for s in cols]);strongsec.columns=cols
    stock3=close.pct_change(3,fill_method=None)*100
    held=close.notna()&(close>=e10)
    below=close.notna()&(close<e10)
    consistent=held.rolling(20).sum().ge(18)&(close>=e20).rolling(20).sum().eq(20)&(e10>e20)
    consistent &= ~(below&below.shift(1,fill_value=False)).rolling(19).max().eq(1)
    tight=(high.rolling(3).max()/low.rolling(3).min()-1<=.045)&(abs(close/e10-1)<=.03)
    resilient=(rank.rolling(5).mean().shift(3)>=80)&(sector3<=-1)&(stock3>=-2)&(stock3-sector3>=1)&held.rolling(4).sum().eq(4)
    reclaim=(close>e10)&(close.shift(1)<e10.shift(1))&consistent
    d=close.diff();gain=d.clip(lower=0).ewm(alpha=1/50,min_periods=50,adjust=False).mean();loss=(-d.clip(upper=0)).ewm(alpha=1/50,min_periods=50,adjust=False).mean()
    # Same RSI convention as the dashboard, mask missing history.
    rsi=(100-100/(1+gain/loss.replace(0,np.nan))).fillna(50)
    gap=(rsi-rsi.ewm(span=23,adjust=False).mean()).round(1).where(gain.notna()&loss.notna()&close.notna())
    near=gap.abs()<=.5;touch=near&~near.shift(1,fill_value=False)
    clean=(gap>0)&gap.shift(1).le(0)&gap.shift(20).lt(0)&gap.shift(1).rolling(20).max().le(0)&touch.shift(2).rolling(19).sum().le(1)
    cross=(close>e20)&(close.shift(1)<=e20.shift(1))
    k1=high.rolling(5).max();k2=high.rolling(4).max();k3=high.rolling(3).max();nh=high>k1.shift(1)
    confirmed=nh.shift(3,fill_value=False)&~nh.shift(2,fill_value=False)&~nh.shift(1,fill_value=False)&~nh&(k3<k2)
    top=high.shift(3).where(confirmed).ffill()
    darvas=(close>top)&(close.shift(1)<=top)&strongsec
    signals=[resilient&tight,reclaim,clean,cross,darvas,consistent&tight&held]
    c,h,l,e=[x.to_numpy(dtype=float) for x in (close,high,low,e20)]
    gate=np.array([s in eligible for s in cols]);begin=max(260,len(dates)-750)
    if not gate.any():raise ValueError("No eligible stocks in price cache")
    books=[];plans={};examples={}
    for si,sig in enumerate(signals):
        print("Research:",STRATEGIES[si],flush=True)
        mask=(sig&(rank>=(65 if si==3 else 70))).fillna(False).to_numpy()&gate[None,:]
        mask[:begin]=False
        for t in range(max(begin,len(dates)-500),len(dates)):
            for j in np.flatnonzero(mask[t]):
                p,trigger,stop,ema=c[t,j],h[t,j],l[t,j],e[t,j]
                if not np.isfinite([p,trigger,stop,ema]).all():continue
                risk=(trigger-stop)/trigger
                if .005<=risk<=.05:
                    plans.setdefault(dates[t],[]).append([cols[j],si,round(float(rank.iloc[t,j]),1),round(float(p),2),round(float(trigger),2),round(float(stop),2),round(float(ema),2),round(float(risk*100),2)])
        mature=mask.copy();mature[len(dates)-MATURITY:]=False
        i,j=np.nonzero(mature)
        for vi,variant in enumerate(VARIANTS):
            ei,ep,sl,xi,xp,r,pct=simulate(c,h,l,e,i,j,variant)
            good=np.flatnonzero((xi>=0)&np.isfinite(r)&np.isfinite(pct))
            days=[]
            for t in np.unique(i[good]):
                q=good[i[good]==t];rv=r[q]
                days.append([int(t),len(q),int((rv>0).sum()),round(float(rv.sum()),6),round(float(rv[rv>0].sum()),6),round(float(-rv[rv<0].sum()),6),round(float(pct[q].sum()),6)])
            books.append({"s":si,"v":vi,"days":days})
            q=good[np.argsort(i[good],kind="stable")[-20:]][::-1]
            examples[str(si)+"-"+str(vi)]=[[cols[j[k]],dates[i[k]],dates[ei[k]],round(float(ep[k]),2),round(float(sl[k]),2),dates[xi[k]],round(float(xp[k]),2),round(float(r[k]),3),round(float(pct[k]),2)] for k in q]
    return {"version":1,"dates":dates,"regime":regime,"strategies":STRATEGIES,"variants":[v[0] for v in VARIANTS],"books":books,"plans":plans,"examples":examples,"maturity":MATURITY,"eligibility_asof":asof,"eligible_count":int(gate.sum())}

def write_research(cache,mapping,path="strategy_research_data.js"):
    eligible,asof=eligibility()
    data=build(cache,mapping,eligible,asof)
    tmp=path+".tmp"
    with open(tmp,"w",encoding="utf-8") as f:f.write("window.STRATEGY_RESEARCH_DATA="+json.dumps(data,separators=(",",":"),allow_nan=False)+";")
    os.replace(tmp,path)
    print("Research ready:",len(data["books"]),"combinations; through",data["dates"][-1],flush=True)

if __name__=="__main__":
    m=pd.read_csv("sectors.csv")
    m["Symbol"]=m["Symbol"].str.strip().str.upper();m["Sector"]=m["Sector"].str.strip()
    cache=pd.read_pickle("prices_hlc.pkl")
    write_research(cache,m.set_index("Symbol")["Sector"].to_dict())
    try:
        from recommendation_journal import update as update_journal
        update_journal(cache)
    except Exception as exc:
        print("Recommendation journal update failed; existing archive retained:",exc)
