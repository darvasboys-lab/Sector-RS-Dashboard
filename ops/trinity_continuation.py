"""Trinity research only. Install beside trinity_deploy.py with --install."""
import hashlib, html, io, json, os, re, shutil, sys, tempfile, zipfile
from pathlib import Path
import trinity_deploy as d

BASE = '2026-12-11'
PIN = '443c112de7919f67cb061561f408ecc42f8be477b392893fc3c892b40c5aeb97'
FAST = 'db10930051d7e83989a10510e9decfefe1dd19be60a196d5c49de86f90d9a8e3'
sha = lambda data: hashlib.sha256(data).hexdigest()

def vault():
    paths = [p for p in (d.ROOT/'research').glob('aman-58.328-*/**/manifest.json')
             if sha(p.read_bytes()) == PIN]
    d.require(paths, 'Frozen benchmark manifest unavailable')
    v = sorted(paths)[-1].parent
    m = json.loads((v/'manifest.json').read_bytes())
    d.require(len(m)==75 and 'verified_prices.pkl' in m, 'Wrong archive')
    for name, digest in m.items():
        d.require(sha((v/name).read_bytes()) == digest, 'Changed frozen file '+name)
    return v

def session(day):
    import pandas as pd
    file = d.APP/'trinity_data_vault'/day[:4]/day[5:7]/(day+'.zip')
    with zipfile.ZipFile(file) as z:
        manifest = json.loads(z.read('manifest.json'))
        d.require(manifest['date']==day and len(set(z.namelist()))==len(z.namelist()),'Archive date or duplicates')
        def read(name):
            data = z.read(name)
            d.require(sha(data)==manifest['sha256'][name], 'Invalid '+name)
            return data
        panel = json.loads(read('strategy_panel.json'))
        d.require(panel['date']==day and panel['verified'] is True and not
                  (panel.get('preview') or panel.get('retained')), 'Invalid daily signal')
        prices = pd.read_csv(io.BytesIO(read('stocks.csv')),index_col='symbol',float_precision='round_trip',keep_default_na=False,na_values=[''])
        d.require(prices.index.is_unique,'Duplicate symbols')
        ranked = [dict(symbol=r['symbol'],sector=r['sector']) for r in panel['ranked']
                  if panel['prices'].get(r['symbol'],{}).get('fresh')]
        d.require(len(set(r['symbol'] for r in ranked))==len(ranked),'Duplicate candidates')
        return prices,ranked,sha(json.dumps(manifest,sort_keys=True).encode())

def replay(end):
    import pandas as pd
    import numpy as np
    v = vault()
    sys.path.insert(0,str(v/'strategy_source'))
    from strategy_g_pause_robustness import Engine, CAPITAL
    from strategy_g_dynamic_sizing import DynamicEngine, RULES
    p = pd.read_pickle(v/'verified_prices.pkl')
    c = p['close'].sort_index().loc[:BASE]
    h,l = (p[k].reindex_like(c) for k in ('high','low'))
    c = c.where(np.isfinite(c)&np.isfinite(h)&np.isfinite(l)&(l>0)&(l<=c)&(c<=h))
    ranks = json.loads((v/'ranked_candidates.json').read_bytes())
    saved = pd.read_csv(v/('equity_'+BASE+'.csv'),keep_default_na=False)
    d.require(end>=BASE and len(saved)==1486 and CAPITAL==1000000,'Benchmark range')
    seals = {}
    if end>BASE:
        live = pd.read_pickle(d.APP/'prices_hlc.pkl')['close'].sort_index()
        days = [t.date().isoformat() for t in live.index if BASE<t.date().isoformat()<=end]
        archives = sorted(f.stem for f in (d.APP/'trinity_data_vault').glob('*/*/????-??-??.zip') if BASE<f.stem<=end)
        d.require(days==archives and days and days[-1]==end,'Missing or inconsistent session archives')
        extra = []
        for day in days:
            data,ranks[day],seals[day] = session(day)
            valid = data.fresh.eq(True)&(data.low>0)&(data.low<=data.close)&(data.close<=data.high)&np.isfinite(data.high)
            row = data.close.where(valid).reindex(c.columns)
            d.require(all(pd.notna(row.get(r['symbol'])) for r in ranks[day]),'Candidate missing frozen universe or price')
            extra.append(row.rename(pd.Timestamp(day)))
        c = pd.concat([c,pd.DataFrame(extra)])
    ema = c.ewm(span=20,adjust=False,min_periods=20).mean()
    b = Engine(c,ema,pd.Timestamp('2020-12-07'),pd.Timestamp(end))
    b.episode = b.episode.astype(int,copy=False)
    r = DynamicEngine(b,CAPITAL,np.full(len(b.days),np.nan)).run(b.compile(ranks),.005,RULES['loss5_10'],trace=True)
    n = len(saved)
    d.require(b.dates[:n]==saved.date.tolist() and r['holdings'][:n]==saved.holdings.tolist() and b.dates[-1]==end,'Frozen holdings or date drift')
    np.testing.assert_allclose(r['equity'][:n],saved.equity,rtol=0,atol=.001)
    d.require(sum(t[2]<=BASE for t in r['trades'])==247 and not any(r[k] for k in ('missingHeldBars','missedEntryFills','delayedExitBars')),'Trade count or coverage failure')
    if end==BASE:
        np.testing.assert_allclose([r['cagrPct'],r['maxDrawdownPct'],r['finalCapital']],[58.328032320606546,-27.818182311442776,15822815.75063667],rtol=0,atol=1e-7)
    else:
        for i in range(n-1,len(b.days)-1):
            for symbol in filter(None,r['holdings'][i].split(';')):
                d.require(np.isclose(live.at[b.days[i],symbol],c.at[b.days[i],symbol],rtol=1e-5,atol=.005),'Review adjusted price basis '+symbol+' '+b.dates[i])
    record = dict(manifest=PIN,sessions=seals,dates=b.dates,equity=r['equity'].tolist(),holdings=r['holdings'],exits=r['sellTrace'],
                  **{k:r[k] for k in ('cagrPct','maxDrawdownPct','finalCapital','completedTrades','entries','cashInterestINR')})
    return record

def seal(record):
    root = d.OPS/'benchmark-58'
    root.mkdir(mode=0o700,exist_ok=True)
    end = record['dates'][-1]
    path = root/(end+'.json')
    previous = sorted(root.glob('????-??-??.json'))
    if previous:
        old = json.loads(previous[-1].read_bytes())
        d.require(previous[-1]<=path and old['sessions'].items()<=record['sessions'].items(),'Session revision')
        n = len(old['dates'])-1
        for key in ('dates','equity','holdings','exits'):
            d.require(record[key][:n]==old[key][:n],'Historical revision '+key)
    raw = json.dumps(record,allow_nan=False,sort_keys=True).encode()
    if path.exists():
        d.require(path.read_bytes()==raw,'Different same-day replay')
    else:
        with tempfile.NamedTemporaryFile(dir=root) as temp:
            temp.write(raw)
            temp.flush()
            os.link(temp.name,path)

def render(stage,r):
    page = stage/'rs_leadership.html'
    src = page.read_text()
    end = r['dates'][-1]
    label = 'Frozen' if end==BASE else 'Provisional'
    pct = r['cagrPct']
    dd = r['maxDrawdownPct']
    card = f"""<a id="tmCagr" class="tm-cagr" href="trinity-history.html">
    <span class="tm-cagr-main"><span class="tm-cagr-label">Research CAGR</span><strong>{pct:.2f}%</strong><span class="tm-cagr-dd">DD {dd:.2f}%</span></span>
    <small>{label} · {end} ↗</small></a>"""
    src,count = re.subn(r'<a id="tmCagr"[^>]*>.*?</a>',lambda _:card,src,flags=re.S)
    d.require(count==1,'Unexpected dashboard header')
    src = src.replace('Original six-year research reported','Superseded study, excluded from current results. Original six-year research reported')
    values = r['equity']
    low,span = min(values),max(values)-min(values)
    points = ' '.join(f'{900*i/(len(values)-1):.2f},{215-210*(v-low)/max(span,1):.2f}' for i,v in enumerate(values))
    held = html.escape(r['holdings'][-1].replace(';',', '))
    pending = html.escape(r['exits'][-1].replace(';',', '))
    rows = ''.join(f'<tr><td>{day}</td><td>₹{amount:,.2f}</td><td>{html.escape(names)}</td></tr>' for day,amount,names in reversed(list(zip(r['dates'],values,r['holdings'],strict=True))))
    out = stage/'trinity-history.html'
    out.write_text(f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Trinity · Historical research</title><style>body{{font:16px/1.55 system-ui;color:#153344;background:#f4f8fa;margin:4vw auto;padding:0 4vw;max-width:900px}}a,b{{color:#006655}}section{{background:white;padding:1rem;border-radius:18px}}h1{{font-size:clamp(24px,5vw,40px);margin:8px 0}}table{{width:100%;font-size:14px}}td{{border-bottom:1px solid #ddd;padding:6px}}details{{overflow:auto}}summary{{cursor:pointer}}</style>
<a href="rs_leadership.html">← Trinity Momentum</a><h1>Historical simulation</h1>
{label} · 7 Dec 2020 – {end}<section><b>CAGR {pct:.6f}% · Maximum drawdown {dd:.6f}%</b>
<h1>₹{values[-1]:,.2f}</h1>Starting capital ₹10,00,000 · {len(values)} sessions
<svg viewBox="0 0 900 220" role="img" aria-label="Portfolio equity over trading sessions"><polyline fill="none" stroke="#007969" stroke-width="2" points="{points}"/></svg>
{r['completedTrades']} closed · {r['entries']-r['completedTrades']} open · Cash interest ₹{r['cashInterestINR']:,.2f}<br>
Model holdings — {held or 'Cash'}<br>Pending exit signals — {pending or 'None'}</section>
<p>Frozen benchmark through 11 Dec 2026 · 58.328032% CAGR · −27.818182% drawdown · 247 completed trades. Archive bfefa9e.</p>
<p>Later sessions use production vault rankings and prices. The engine suppresses new selections on its last two dates, so the latest equity and holdings can change on the next replay. Independent exchange checks remain pending.</p>
<p>Adjusted prices, fractional units, 0.5% round-trip cost and 6% annual idle cash assumption. Separate from forward tracking and personal holdings.</p>
<details><summary>Daily equity and model holdings</summary><table>{rows}</table></details>""")
    page.write_text(src)

def build(stage):
    end = d.read_data(stage/'dashboard_update_status.js')['target']
    d.require(end==d.verify_session(d.APP),'Stage session differs')
    r = replay(end)
    render(stage,r)
    seal(r)
    print('Research replay',end,r['cagrPct'],r['completedTrades'],flush=True)

MARK = '        pack(stage)\n'
HOOK = MARK + '''        try:
            run(PYTHON, "-B", OPS/"trinity_continuation.py", "--build", stage, cwd=OPS, timeout=300)
        except Exception:
            if os.environ.get("TRINITY_STRICT_INSTALL") == "1":
                raise
            print("Research unavailable. Check refresh journal.",flush=True)
            (stage/"trinity-history.html").unlink(missing_ok=True)
            page = stage/"rs_leadership.html"
            page.write_text(re.sub(r'<a id="tmCagr"[^>]*>.*?</a>', '<span id="tmCagr" class="tm-cagr">Research unavailable</span>', page.read_text(), flags=re.S))
'''

def install(remove=False):
    with d.lock():
        fast = d.OPS/'trinity_fast.py'
        d.require(sha(fast.read_bytes())==FAST,'Review changed Phase 4 publisher')
        script = d.SCRIPT
        original = script.read_text()
        d.require(original.count(MARK)==1 and (HOOK in original)==remove,'Unexpected publisher state')
        patched = original.replace(HOOK,MARK) if remove else original.replace(MARK,HOOK)
        prior = d.CURRENT.resolve(strict=True)
        d.require(d.verify_session(d.APP)==d.verify_session(prior),'Release date mismatch')
        backup = Path(tempfile.mkdtemp(dir=d.OPS,prefix='before-history-'))
        print('Backup',backup,flush=True)
        shutil.copy2(script,backup/script.name)
        (backup/'release').write_text(str(prior))
        scope = dict(__name__='preview',__file__=str(script))
        exec(compile(patched,str(script),'exec'),scope)
        os.environ['TRINITY_STRICT_INSTALL']='1'
        stage = scope['create_release'](d.APP)
        d.require((stage/'trinity-history.html').is_file()!=remove,'History page check')
        for file in prior.iterdir():
            if file.is_file() and file.name not in ('rs_leadership.html','trinity-history.html'):
                d.require(file.read_bytes()==(stage/file.name).read_bytes(),'Unexpected change '+file.name)
        def replace(source):
            tmp = backup/'next'
            tmp.write_text(source)
            shutil.copymode(script,tmp)
            tmp.replace(script)
        try:
            replace(patched)
            d.publish(stage)
            d.require(d.CURRENT.resolve()==stage,'Publish failed')
        except BaseException:
            replace(original)
            d.publish(prior)
            raise
        print('Removed' if remove else 'Installed',stage)

if __name__=='__main__':
    if sys.argv[1:]==['--install']: install()
    elif sys.argv[1:]==['--rollback']: install(True)
    elif len(sys.argv)==3 and sys.argv[1]=='--build': build(Path(sys.argv[2]))
    else: raise SystemExit('Use --install or --rollback')
