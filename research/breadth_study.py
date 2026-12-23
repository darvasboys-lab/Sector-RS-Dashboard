"""Read-only Trinity breadth study. Run only against your own trusted local Trinity cache."""
from pathlib import Path
import hashlib, json, sys, zipfile
import numpy as np
import pandas as pd

def require(ok,msg):
    if not ok: raise SystemExit(msg)

def unpack(data):
    return json.loads(data.decode("utf-8-sig").split("=",1)[1].strip().rstrip(";"))

def inputs():
    sys.path.insert(0,str(Path.cwd()))
    from eligible_breadth import read_eligible, calculate
    names,asof=read_eligible()
    raw=unpack(Path("eligible_breadth_data.js").read_bytes())
    require(raw["symbols"]==names and raw["asof"]==asof,"Eligibility mismatch. Retry after refresh.")
    close=pd.read_pickle("prices_hlc.pkl")["close"].sort_index()
    require(close.index.is_unique and close.columns.is_unique,"Duplicate dates or symbols")
    close=close.where(np.isfinite(close)&(close>0))
    close.index=pd.DatetimeIndex(close.index).tz_localize(None).normalize()
    require(close.index.is_unique,"Duplicate sessions")
    end=close.index[-1].date().isoformat()
    require(raw["latest_cache_date"]==end and end in raw["rows"],"Cache and breadth dates differ. Retry after refresh.")
    frame=close.reindex(columns=names)
    check=calculate(frame,names)
    start=close.index[-1]-pd.DateOffset(years=6)
    dates=close.index[close.index>start]
    def same(d):
        k=d.date().isoformat()
        return k in check and k in raw["rows"] and np.allclose(
            np.array(check[k],float),np.array(raw["rows"][k],float),atol=.00011,rtol=0,equal_nan=True)
    require(all(same(d) for d in dates if d.date().isoformat() in check or d.date().isoformat() in raw["rows"]),
            "Saved chart and reconstructed scores disagree. Retry with a completed refresh.")
    mask=frame.notna() & (frame.notna().cumsum()>=200)
    score=pd.Series({pd.Timestamp(k):v[0] for k,v in raw["rows"].items()}).reindex(close.index)
    print("TRINITY | current eligibility replay | closes",str(dates[0].date()),"to",end)
    print("Eligibility as of",asof,"| eligible",len(names),"| matched columns",len(set(names)&set(close.columns)))
    print("Latest: score, 5-session change, % above EMA10/20/50/200, count:",raw["rows"][end])
    if len(score)>1:print("Previous %.2f | daily change %+.2f pts"%(score.iloc[-2],score.diff().iloc[-1]))
    print("Saved/recomputed scores matched:",score.loc[dates].count(),"| denominator min/median/max:",mask.loc[dates].sum(axis=1).agg(['min','median','max']).tolist())
    return close,frame,mask,score,start

def outcomes(c,m,s,start):
    df=pd.DataFrame(dict(B=s,d1=s.diff(),d5=s.diff(5),n=m.sum(axis=1)),index=c.index)
    for h,lag in [(1,0),(5,0),(10,0),(20,0),(10,1)]:
        k=str(h) if lag==0 else 'lag'
        ret=100*(c.shift(-h-lag)/c.shift(-lag)-1).where(m)
        avail=ret.count(axis=1)
        ok=(avail>=df.n*.95)&(df.n>0)
        df['R'+k]=ret.mean(axis=1).where(ok)
        df['P'+k]=(100*(ret>0).sum(axis=1)/avail.replace(0,np.nan)).where(ok)
        if k=='10':
            df['coverage']=100*avail/df.n.replace(0,np.nan)
            df['end']=pd.Series(c.index,index=c.index).shift(-10)
            df['maxabs']=ret.abs().max(axis=1)
    return df[df.index>start].copy()

def summary(df,name):
    a=df.dropna(subset=['R10','B'])
    if a.empty:return
    r=a.R10
    print('%-15s %4d %6.1f %6.2f %6.2f %6.2f %6.2f %6.2f %5.1f %5.1f %5.1f %6.2f %6.2f'%(
        name,len(a),a.B.mean(),df.R1.mean(),df.R5.mean(),r.mean(),df.R20.mean(),r.median(),
        100*(r>0).mean(),a.P10.mean(),100*(a.P10>50).mean(),r.quantile(.1),df.Rlag.mean()))

def tables(df):
    v=df.dropna(subset=['B'])
    if not len(v):return
    print('Scores: mean %.2f | median %.2f | p10 %.2f | p90 %.2f | sessions %d'%(v.B.mean(),v.B.median(),v.B.quantile(.1),v.B.quantile(.9),len(v)))
    complete=df.iloc[:-10]
    print('10D usable %d/%d | endpoint coverage median %.2f%% | dates with any absolute 10D move >100%%: %d'%(complete.R10.count(),len(complete),complete.coverage.median(),(complete.maxabs>100).sum()))
    print('Group            N10  AvgB     R1     R5    R10    R20  Med10  Win%  Up%   Maj%    P10 Lag10')
    summary(v,'All')
    edges=[0,20,25,30,35,40,45,50,55,60,65,70,80,101]
    for lo,hi in zip(edges,edges[1:]):
        summary(v[(v.B>=lo)&(v.B<hi)],f'{lo}-<{hi}' if hi<101 else '80-100')
    for year,g in v.groupby(v.index.year):summary(g,str(year))
    for lo,hi in [(0,25),(25,45),(45,60),(60,80),(80,101),(30,35)]:
        a=v[(v.B>=lo)&(v.B<hi)]
        for d in (['d1','d5'] if lo==30 else ['d5']):
            for tag,sel in [('up',a[d]>0),('down',a[d]<0)]:
                summary(a[sel],f'{lo}-{hi} {d} {tag}')
    print('Returns in %. Bands include lower bound, exclude upper. N10 is signal dates with valid 10-session returns.')
    print('R = mean equal-weight forward return. Med10 = median basket return; Win = % positive baskets; Up = mean % advancing stocks; Maj = % dates with majority up; P10 = 10th percentile basket return. Lag10 enters next close.')
    print('Horizons use their own available dates; recent unfinished windows omitted. Gross returns; no costs.')

def validation(df,cut):
    train=df[(df.end<=cut)&df.B.notna()&df.R10.notna()]
    test=df[(df.index>cut)&df.B.notna()&df.R10.notna()]
    print('Development through',cut.date(),'n=',len(train),'| later unseen sessions n=',len(test))
    if len(train)<500 or len(test)<250:
        print('Insufficient history to test cutoffs.');return
    # Select one split on development data for each objective. Require both sides
    # to have >=15% of dates. No threshold tuning on the holdout.
    rng=np.random.default_rng(401)
    n=len(test); block=20
    ids=(rng.integers(0,n,size=(3000,(n+block-1)//block,1))+np.arange(block))%n
    ids=ids.reshape(len(ids),-1)[:,:n]
    print('Above/equal minus below; later-period 95% circular 20-session block intervals. High return alone does not establish broad momentum.')
    def gap(a,metric,t):
        high=a.B>=t
        return a.loc[high,metric].mean()-a.loc[~high,metric].mean()
    candidates=[t for t in range(15,86,5) if .15<=(train.B>=t).mean()<=.85]
    if not candidates:
        print('No supported split.');return
    for target in ['P10','R10']:
        t=max(candidates,key=lambda t:gap(train,target,t))
        print('Selected for',target,'cut',t,'| development gap %+.2f'%gap(train,target,t))
        summary(test[test.B<t],'Later below')
        summary(test[test.B>=t],'Later above=')
        for metric in ['P10','R10']:
            x=test[metric].to_numpy()[ids]
            high=(test.B.to_numpy()[ids]>=t)
            nh=high.sum(axis=1);ok=(nh>0)&(nh<n)
            if min((test.B>=t).sum(),(test.B<t).sum())<40 or ok.mean()<.975:
                print(metric,'too few independent periods for a reliable split');continue
            diff=(x*high).sum(axis=1)[ok]/nh[ok]-(x*~high).sum(axis=1)[ok]/(n-nh[ok])
            low,upper=np.quantile(diff,[.025,.975])
            print('%s later gap %+.2f pp [%.2f, %.2f]'%(metric,gap(test,metric,t),low,upper))
    print("Existing app levels on later dates (no cutoff selection):")
    for label,z in [('Below 45',test.B<45),('60 or more',test.B>=60)]:
        summary(test[z],label)
    weaker=test.B.to_numpy()[ids]<45
    stronger=test.B.to_numpy()[ids]>=60
    use=weaker.any(axis=1)&stronger.any(axis=1)
    if use.mean()>=.975 and min((test.B<45).sum(),(test.B>=60).sum())>=40:
        for metric in ['P10','R10']:
            x=test[metric].to_numpy()[ids]
            gap_draws=(x*stronger).sum(axis=1)[use]/stronger.sum(axis=1)[use]-(x*weaker).sum(axis=1)[use]/weaker.sum(axis=1)[use]
            left,right=np.quantile(gap_draws,[.025,.975])
            print('60+ minus <45 %s gap %+.2f pp [%.2f, %.2f]'%(metric,test.loc[test.B>=60,metric].mean()-test.loc[test.B<45,metric].mean(),left,right))
    else:print('Sparse regimes: cannot estimate the 60+ vs <45 gap reliably.')
    print('Fixed app boundaries on later dates:')
    for lo,hi in [(0,25),(25,45),(45,60),(60,80),(80,101)]:
        summary(test[(test.B>=lo)&(test.B<hi)],f'{lo}-<{hi}')

def archived(close,start):
    # Use only the score and constituents sealed in each dated research pack.
    files=sorted(Path('trinity_data_vault').glob('*/*/????-??-??.zip'))
    seen={};bad=0
    for path in files:
        try:
            d=pd.Timestamp(path.stem)
            if d<=start or d not in close.index:continue
            with zipfile.ZipFile(path) as z:
                m=json.loads(z.read('manifest.json'))
                key='eligible_breadth_data.js';data=z.read(key)
                if hashlib.sha256(data).hexdigest()!=m['sha256'][key]:raise ValueError()
                a=unpack(data)
                if (m['date']!=path.stem or a['asof']>path.stem or a['latest_cache_date']!=path.stem):raise ValueError()
                seen[d]=(a['rows'][path.stem],a['symbols'])
        except (ValueError,KeyError,TypeError,IndexError,OSError,zipfile.BadZipFile):bad+=1
    print('Dated archive | usable packs',len(seen),'| invalid/unavailable packs',bad)
    if not seen:return
    print('Archive dates',min(seen).date(),'to',max(seen).date())
    if len(seen)<30:
        print('Too short for separate historical-membership estimates.');return
    mask=close.notna()&(close.notna().cumsum()>=200)
    score=pd.Series(np.nan,index=close.index)
    for d,(r,names) in seen.items():
        mask.loc[d]&=close.columns.isin(names)
        if mask.loc[d].sum()==r[6] and set(names)<=set(close.columns):
            score.at[d]=r[0]
    mask.loc[score.isna()]=False
    print('Separate archived-membership check; exact roster coverage and denominator required. Outcomes use latest adjusted prices.')
    hist=outcomes(close,mask,score,start)
    tables(hist)
    validation(hist,close.index[-1]-pd.DateOffset(years=2))

if __name__=='__main__':
    close,frame,mask,score,start=inputs()
    study=outcomes(frame,mask,score,start)
    print('Current roster replay has selection/survivorship bias. Overlapping horizons are not independent trades.')
    tables(study)
    validation(study,close.index[-1]-pd.DateOffset(years=2))
    archived(close,start)
    print('END TRINITY BREADTH STUDY')
