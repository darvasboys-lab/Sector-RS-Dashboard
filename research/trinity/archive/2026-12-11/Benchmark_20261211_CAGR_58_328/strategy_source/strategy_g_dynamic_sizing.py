"""Research only: entry sizing overlays for original Strategy G.
Place beside strategy_g_pause_robustness.py. Never changes live strategy files.
"""
import argparse, hashlib, json, math
from datetime import datetime
from pathlib import Path
from collections import defaultdict
import numpy as np
import pandas as pd

OUT = Path('strategy_g_dynamic_sizing')
RULES = {
    'static75': ('static', .75), 'static50': ('static', .50),
    'loss3_5': ('loss', 3, 5), 'loss3_10': ('loss', 3, 10),
    'loss5_5': ('loss', 5, 5), 'loss5_10': ('loss', 5, 10),
    'breadth20': ('breadth',), 'drawdown10_20': ('drawdown',),
}
CONTROL = ('static', 1.)

def good(v): return math.isfinite(v) and v > 0

def factor(rule, i, until, breadth, dd):
    kind = rule[0]
    if kind == 'static': return rule[1]
    if kind == 'loss': return .5 if i < until else 1.
    if kind == 'breadth':
        # Insufficient breadth coverage is not silently treated as a strong market.
        if not math.isfinite(breadth): return .5
        return .5 if breadth < 35 else .75 if breadth < 50 else 1.
    if kind == 'drawdown': return .5 if dd <= -.20 else .75 if dd <= -.10 else 1.
    raise ValueError(rule)

def stats(values, initial, years):
    a=np.r_[initial,values]; dd=a/np.maximum.accumulate(a)-1
    cagr=100*((a[-1]/initial)**(1/years)-1) if years>0 else None
    mdd=100*float(dd.min()); underwater=longest=0
    for v in dd:
        underwater=underwater+1 if v<0 else 0; longest=max(longest,underwater)
    return dict(cagrPct=cagr,maxDrawdownPct=mdd,calmar=cagr/(-mdd) if cagr is not None and mdd<0 else None,
                longestUnderwaterSessions=longest)

class DynamicEngine:
    def __init__(self, base, capital, breadth):
        self.base=base; self.capital=float(capital); self.breadth=np.asarray(breadth,float)
        assert len(self.breadth)==len(base.days)
    def run(self, choices, cost, rule=CONTROL, trace=False):
        b=self.base; c=b.c; e=b.e; half=cost/2; cash=self.capital
        pos={}; pending=[]; sell={}; streak=0; until=-1
        events=missing=missed=delayed=count=wins=reduced=entries=reduced_entries=0
        invested_pct=interest_total=0.; peak=self.capital
        equity=np.empty(len(b.days)); holdings=[]; cash_curve=[]; sell_trace=[]; trades=[]; factors=[]
        for i,row in enumerate(choices):
            gain=cash*b.interest[i]; cash+=gain; interest_total+=gain
            price=c[i]; ema=e[i]
            for s in list(sell):
                v=float(price[s])
                if not good(v): delayed+=1; continue
                sector,units,paid,mark,entry_i=pos.pop(s)
                net=units*v*(1-half); cash+=net; count+=1; wins+=int(net>paid)
                streak=streak+1 if net<paid else 0
                if rule[0]=='loss' and streak>=rule[1]:
                    until=max(until,i+rule[2]); events+=1; streak=0
                signal=sell.pop(s)
                if trace: trades.append((b.names[s],b.dates[entry_i],b.dates[i],b.dates[signal],net-paid))
            for s,sector,budget,f in pending:
                v=float(price[s])
                if s in pos or len(pos)>=3 or not good(v) or budget>cash+1e-7:
                    missed+=1; continue
                budget=min(cash,budget)
                if budget<=0: continue
                pos[s]=[sector,budget/(v*(1+half)),budget,v,i]; cash-=budget
                entries+=1; reduced_entries+=int(f<1)
            pending=[]
            for s,p in pos.items():
                v=float(price[s])
                if not good(v): missing+=1; continue
                p[3]=v; em=float(ema[s])
                if not good(em): missing+=1
                if s not in sell and good(em) and v<em: sell[s]=i
            invested=sum(p[1]*p[3]*(1-half) for p in pos.values())
            eq=cash+invested; equity[i]=eq; invested_pct+=invested/eq
            peak=max(peak,eq); f=factor(rule,i,until,self.breadth[i],eq/peak-1)
            reduced+=int(f<1)
            if trace:
                holdings.append(';'.join(sorted(b.names[s] for s in pos))); cash_curve.append(cash)
                sell_trace.append(';'.join(sorted(b.names[s] for s in sell))); factors.append(f)
            if i>=len(choices)-2 or len(pos)>=3: continue
            remain=cash; sectors={p[0] for p in pos.values()}; slots=3-len(pos)
            for s,sector in row:
                if slots<=0 or remain<=1e-8: break
                if s in pos or sector in sectors: continue
                budget=min((1/3)*eq*f,remain)
                pending.append((s,sector,budget,f)); sectors.add(sector); slots-=1; remain-=budget
        r=stats(equity,self.capital,b.years)
        r.update(finalCapital=float(equity[-1]),completedTrades=count,winRatePct=100*wins/count if count else None,
                 avgCapitalInvestedPct=100*invested_pct/len(choices),cashInterestINR=interest_total,
                 missingHeldBars=missing,missedEntryFills=missed,delayedExitBars=delayed,
                 reducedSessions=reduced,reductionEvents=events,entries=entries,reducedEntries=reduced_entries)
        # Chronological diagnostic, continuous positions/cash; not independent holdout.
        j=b.pre2024
        if 0<j<len(equity)-1:
            pre=stats(equity[:j+1],self.capital,(b.days[j]-b.days[0]).days/365.2425)
            post=stats(equity[j+1:],equity[j],(b.days[-1]-b.days[j]).days/365.2425)
            r.update({prefix+k[0].upper()+k[1:]:v for prefix,z in [('pre2024',pre),('post2024',post)] for k,v in z.items()})
        if trace:r.update(equity=equity,holdings=holdings,cashCurve=cash_curve,sellTrace=sell_trace,trades=trades,factors=factors)
        return r

def assert_parity(base, engine, cc, cost):
    a=base.run(cc,cost,trace=True); z=engine.run(cc,cost,trace=True)
    for k in ('equity','cashCurve'): np.testing.assert_allclose(a[k],z[k],rtol=1e-11,atol=1e-7)
    for k in ('holdings','sellTrace','completedTrades','missingHeldBars','missedEntryFills','delayedExitBars'):
        assert a[k]==z[k],k
    assert [t[:4] for t in a['trades']]==[t[:4] for t in z['trades']]
    np.testing.assert_allclose([t[4] for t in a['trades']],[t[4] for t in z['trades']],rtol=1e-10,atol=1e-6)
    for k in ('cagrPct','maxDrawdownPct','finalCapital','avgCapitalInvestedPct','cashInterestINR'):
        assert math.isclose(a[k],z[k],rel_tol=1e-10,abs_tol=1e-7),k

def self_test():
    assert factor(('breadth',),0,-1,34.99,0)==.5
    assert factor(('breadth',),0,-1,35,0)==.75
    assert factor(('breadth',),0,-1,50,0)==1
    assert factor(('breadth',),0,-1,float('nan'),0)==.5
    assert factor(('drawdown',),0,-1,60,-.1)==.75
    assert factor(('drawdown',),0,-1,60,-.2)==.5
    assert factor(('loss',3,5),4,9,60,0)==.5 and factor(('loss',3,5),9,9,60,0)==1
    # Construct one stock with repeated realized losses; no cash interest for exact arithmetic.
    from types import SimpleNamespace
    days=pd.bdate_range('2020-01-01',periods=24)
    c=np.array([100,100,90,80,100,100,90,80]*3,float)[:,None]
    b=SimpleNamespace(c=c,e=np.full_like(c,95),days=days,dates=[str(t.date()) for t in days],
                      names=['A'],interest=[0.]*len(days),years=(days[-1]-days[0]).days/365.2425,pre2024=-1)
    ch=[((0,'A'),)]*len(days); eng=DynamicEngine(b,900,np.full(len(days),60.))
    full=eng.run(ch,0,trace=True); half=eng.run(ch,0,('static',.5),True)
    assert full['cashCurve'][1]==600 and half['cashCurve'][1]==750
    assert full['holdings']==half['holdings'] and full['sellTrace']==half['sellTrace']
    loss=eng.run(ch,0,('loss',1,3),True)
    assert loss['reductionEvents']>0 and loss['reducedEntries']>0
    assert loss['factors'][2]==1 and loss['factors'][3]==.5 and loss['factors'][6]==1
    assert min(loss['cashCurve'])>=-1e-7
    # Identical decisions through date k when future breadth is changed.
    a=DynamicEngine(b,900,np.full(len(days),60.)).run(ch,0,('breadth',),True)
    alt=np.full(len(days),60.); alt[12:]=10
    z=DynamicEngine(b,900,alt).run(ch,0,('breadth',),True)
    np.testing.assert_array_equal(a['equity'][:13],z['equity'][:13])
    print('PASS: allocation, loss trigger/expiry, breadth thresholds, drawdown thresholds, cash and future-breadth isolation.',flush=True)

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--seeds',type=int,default=100)
    ap.add_argument('--self-test',action='store_true'); ap.add_argument('--allow-changed-inputs',action='store_true')
    args=ap.parse_args(); self_test()
    if args.self_test:return
    if not 1<=args.seeds<=1000:raise ValueError('seeds must be 1..1000')
    import strategy_g_pause_robustness as p
    p.self_test()
    g=p.g
    saved=json.loads((g.OUT/'report.json').read_text(encoding='utf8'))
    prior=next(r for r in saved['results'] if r['name']=='G1_control' and abs(r['costPct']-.5)<1e-9)
    start=pd.Timestamp(prior['start']); end=pd.Timestamp(prior['end'])
    cache=pd.read_pickle('prices_hlc.pkl'); raw=cache['close'].sort_index(); now=datetime.now(p.IST)
    quality,_=p.freshness(cache.get('refresh_meta'),str(raw.index[-1].date()),now)
    idx=raw.index if quality['verified'] else raw.index[:-1]
    idx=idx[idx<pd.Timestamp(now.date())] if (now.hour,now.minute)<(15,45) else idx[idx<=pd.Timestamp(now.date())]
    if end not in idx or raw.index[0]>start-pd.Timedelta(days=400):raise ValueError('Original G1 period/warmup unavailable')
    m=pd.read_csv('sectors.csv'); mapping=dict(zip(m.Symbol.str.strip().str.upper(),m.Sector.str.strip()))
    allowed,asof=p.read_eligible(); eligible=set(allowed)
    sliced={k:v.loc[v.index<=end] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
    raw=raw.loc[:end]; h=sliced['high'].reindex_like(raw); l=sliced['low'].reindex_like(raw)
    c=raw.where(np.isfinite(raw)&(raw>0)&np.isfinite(h)&np.isfinite(l)&(h>=raw)&(l<=raw)&(l>0))
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    o=sliced.get('open'); o=o.reindex_like(c) if isinstance(o,pd.DataFrame) else c*float('nan')
    print('Matched period:',start.date(),end.date(),'| eligible',len(eligible),'| asof',asof,flush=True)
    radar=p.build(sliced,mapping,eligible,asof,snapshot_limit=None)
    macro=p.read_js('macro_data.js','MACRO_DATA'); choices={}; regimes={}
    for t in c.loc[start:end].index:
        d=str(t.date()); snap=radar['dates'][d]; ms=p.macro_snapshot(d,macro); regimes[d]=snap['regime']
        choices[d]=[dict(symbol=r['symbol'],sector=r['sector'],state=r['state'],priority=p.rotation_priority(r,p.macro_score(r['sector'],ms))) for r in p.dashboard_rank(snap['rows'],ms,eligible)]
    del radar,cache,sliced,raw
    hashes={'validatedClose':hashlib.sha256(pd.util.hash_pandas_object(c,index=True).values.tobytes()).hexdigest(),
            'rankedCandidates':hashlib.sha256(json.dumps(choices,sort_keys=True).encode()).hexdigest()}
    previous=json.loads((p.OUT/'report.json').read_text(encoding='utf8')); old=previous['inputHashes']
    changed=[k for k,v in hashes.items() if old.get(k)!=v]
    if changed and not args.allow_changed_inputs:raise ValueError(f'Prior pause study inputs changed: {changed}. Re-run prior study or explicitly use --allow-changed-inputs for a new matched study.')
    print('Prior pause inputs:', 'CHANGED (new matched study)' if changed else 'MATCH',flush=True)
    cols=[s for s in c.columns if s in eligible]
    if not cols:raise ValueError('No eligible breadth columns')
    valid=c[cols].notna()&e[cols].notna(); denominator=valid.sum(axis=1)
    breadth=(100*((c[cols]>e[cols])&valid).sum(axis=1)/denominator).where(denominator>=.8*len(eligible)).loc[start:end]
    print('Breadth valid sessions:',int(breadth.notna().sum()),'/',len(breadth),flush=True)
    base=p.Engine(c,e,start,end); base.episode=base.episode.astype(int,copy=False)
    eng=DynamicEngine(base,p.CAPITAL,breadth.to_numpy())
    checks=[('original',choices)]+[(path,ch) for _,_,path,_,ch in p.paths(choices,eligible,1)]
    for label,ch in checks:
        for cost in (.005,.01):
            p.validate(base,c,e,h,l,o,ch,regimes,start,end,cost,0,0)
            assert_parity(base,eng,base.compile(ch),cost)
        print('PASS: full-history baseline parity',label,flush=True)
    del c,e,h,l,o,checks
    OUT.mkdir(exist_ok=True); rows=[]; controls=[]
    def valid(r):return not any(r[k] for k in ('missingHeldBars','missedEntryFills','delayedExitBars'))
    def process(ch,family,path,seed):
        cc=base.compile(ch)
        for cost in (.005,.01):
            control=eng.run(cc,cost); meta=dict(family=family,path=path,seed=seed,costPct=100*cost)
            controls.append({**meta,**control})
            results={name:eng.run(cc,cost,rule) for name,rule in RULES.items()}
            for name,r in results.items():
                z={**meta,**r,'rule':name,'validPair':valid(r) and valid(control)}
                for metric in ('cagrPct','maxDrawdownPct','calmar','avgCapitalInvestedPct','post2024CagrPct','post2024MaxDrawdownPct'):
                    x=r.get(metric); y=control.get(metric); z['control_'+metric]=y
                    z['delta_'+metric]=x-y if x is not None and y is not None else None
                for static in ('static75','static50'):
                    ref=results[static]; z['valid_'+static]=valid(r) and valid(ref)
                    z['deltaCalmar_'+static]=r['calmar']-ref['calmar'] if r['calmar'] is not None and ref['calmar'] is not None else None
                rows.append(z)
            if family=='original':
                print(f'\nORIGINAL | cost {cost*100:.2f}% | control CAGR {control["cagrPct"]:.2f}% DD {control["maxDrawdownPct"]:.2f}% Calmar {control["calmar"]:.2f}',flush=True)
                for name,r in results.items():print(f'{name:20s} CAGR {r["cagrPct"]:7.2f}% DD {r["maxDrawdownPct"]:7.2f}% Calmar {r["calmar"] or 0:5.2f} exposure {r["avgCapitalInvestedPct"]:6.2f}% valid {valid(r) and valid(control)}',flush=True)
    process(choices,'original','original',None)
    for i,f,path,seed,ch in p.paths(choices,eligible,args.seeds):
        process(ch,f,path,seed)
        if path.endswith('_B') and ((i+1)%5==0 or i+1==args.seeds):
            print(f'Seeds {i+1}/{args.seeds} | paths {(i+1)*5} | tests {len(rows)}',flush=True)
            pd.DataFrame(rows).to_csv(OUT/'paired_runs.partial.csv',index=False)
    df=pd.DataFrame(rows); df.to_csv(OUT/'paired_runs.csv',index=False); pd.DataFrame(controls).to_csv(OUT/'controls.csv',index=False)
    df[df.family=='original'].to_csv(OUT/'original.csv',index=False)
    summaries=[]; alt=df[df.family!='original']
    for (cost,name),group in alt.groupby(['costPct','rule']):
        for family in ['ALL','same_sector','top10','all','half_universe']:
            rawgroup=group if family=='ALL' else group[group.family==family]; a=rawgroup[rawgroup.validPair]
            s=dict(costPct=cost,rule=name,family=family,total=len(rawgroup),valid=len(a))
            if len(a):
                dc=a.delta_cagrPct; dd=a.delta_maxDrawdownPct
                s.update(medianCAGR=a.cagrPct.median(),medianDD=a.maxDrawdownPct.median(),medianCalmar=a.calmar.median(),
                         medianDeltaCAGR=dc.median(),medianDeltaDD=dd.median(),medianDeltaCalmar=a.delta_calmar.median(),
                         bothImprovePct=100*((dc>1e-9)&(dd>1e-9)).mean(),ddImprovePct=100*(dd>1e-9).mean(),
                         retain90CagrImproveDDPct=100*((a.cagrPct>=.9*a.control_cagrPct)&(dd>1e-9)).mean(),
                         targetPct=100*((a.cagrPct>=40)&(a.maxDrawdownPct>=-25)).mean(),
                         medianExposure=a.avgCapitalInvestedPct.median(),medianReducedEntries=a.reducedEntries.median(),
                         medianPost2024DeltaCAGR=a.delta_post2024CagrPct.median(),medianPost2024DeltaDD=a.delta_post2024MaxDrawdownPct.median())
                for static in ('static75','static50'):
                    q=a[a['valid_'+static]]['deltaCalmar_'+static].dropna()
                    s['beatCalmar_'+static+'Pct']=100*(q>1e-9).mean() if len(q) else None
            summaries.append(s)
    out=pd.DataFrame(summaries); out.to_csv(OUT/'summary.csv',index=False)
    for cost in (.5,1.):
        print(f'\nROBUSTNESS | cost {cost:.2f}% | {args.seeds*5} alternate paths per rule',flush=True)
        a=out[(out.family=='ALL')&(out.costPct==cost)]
        print(a.to_string(index=False,columns=['rule','valid','total','medianCAGR','medianDD','medianDeltaCAGR','medianDeltaDD','medianDeltaCalmar','bothImprovePct','retain90CagrImproveDDPct','beatCalmar_static75Pct','beatCalmar_static50Pct'],float_format=lambda x:f'{x:.2f}'),flush=True)
    p.write_json(OUT/'report.json',dict(period=[str(start.date()),str(end.date())],eligibleCount=len(eligible),eligibilityAsOf=asof,seeds=args.seeds,tests=len(rows),rules=RULES,inputHashes=hashes,changedInputs=changed,breadthValidSessions=int(breadth.notna().sum()),breadthTotalSessions=len(breadth),limitations=['Entry allocations only; open positions and exits unchanged, pending entries use prior signal size. Loss window includes trigger close, consecutive completed losses in execution order, non-loss resets streak.','Breadth is eligible stocks above EMA20 at signal close; missing coverage below 80% leads to half-size. Retrospective eligibility can introduce survivorship bias.','Same historical market sample and same randomized candidates, not independent time validation. Post-2024 is a continuous-path diagnostic only.','Static controls are fixed entry weights, not daily rebalanced exposures; their realized exposures differ. Cash yield assumed 6% and costs match prior study. Invalid pairs excluded and counted. No live orders.']))
    partial=OUT/'paired_runs.partial.csv'
    if partial.exists():partial.unlink()
    print('Report:',OUT/'report.json','| summary.csv | original.csv | paired_runs.csv',flush=True)

if __name__=='__main__':main()
