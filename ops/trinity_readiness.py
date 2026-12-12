"""Stage 1. Apply to staged releases and existing private bot only."""
import hashlib, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

def edit(src, old, new):
    if src.count(old)!=1:
        raise ValueError('Review version before patching '+old[:45])
    return src.replace(old,new)

def dashboard(stage):
    page=stage/'rs_leadership.html'
    src=page.read_text()
    card=re.findall(r'<a id="tmCagr"[^>]*>.*?</a>',src,re.S)
    if len(card)!=1 or '70.02%' not in card[0]:
        raise ValueError('Review benchmark header')
    src=edit(src,card[0],'''<a id="tmCagr" class="tm-cagr" href="#trinityMethodology" title="Frozen simulation · 7 Dec 2020 to 11 Dec 2026 · retrospective universe · 247 completed trades">
    <span class="tm-cagr-main"><span class="tm-cagr-label">Simulated CAGR</span><strong>58.33%</strong><span class="tm-cagr-dd">DD −27.82%</span></span>
    <small>2020–26 · Retrospective universe</small></a>''')
    src,n=re.subn(r'<li>Original six-year research reported .*?</li>', '''<li>Frozen simulated backtest · 7 Dec 2020 to 11 Dec 2026 · retrospective universe · 58.328032% CAGR · −27.818182% maximum drawdown · 247 completed trades. Archive bfefa9e. Exchange price verification pending. Separate from the paper model and personal returns.</li>''',src)
    if n!=1: raise ValueError('Review research description')
    src=src.replace('Research period 7 December 2020–7 December 2026','Research period 7 December 2020–11 December 2026').replace('Alternative-path robustness','Earlier study only. Alternative-path robustness')
    for name in ('trinity_performance.js','trinity_actual_portfolio.js'):
        src,n=re.subn(re.escape(name)+r'\?v=[^"]+',name+'?v=ready-dec13',src)
        if n!=1: raise ValueError(name)
    page.write_text(src)
    perf=stage/'trinity_performance.js'
    js=edit(perf.read_text(),'Research model · separate portfolio','Paper model · since 8 Dec 2026')
    js=edit(js,'    const tile=make("div","tp-tile");tile.append','''    if(key==="inceptionCagr"||key==="yearCagr"){
      const start=key==="yearCagr"?"2027-01-01":data?.rows?.[0]?.[0];
      if(!data?.complete||!(Date.parse(data.date)-Date.parse(start)>=90*86400000))continue;
    }
    const tile=make("div","tp-tile");tile.append''')
    perf.write_text(js.replace('CAGR provisional before one year','Annualised figures hidden for the first 90 days'))
    actual=stage/'trinity_actual_portfolio.js'
    js=edit(actual.read_text(),'const m=stockMetrics(slots,lastLive)','const m=stockMetrics((Array.isArray(slots)?slots:[]).filter(h=>h?.actualFills?.length),lastLive)')
    js=edit(js,'No confirmed holdings.','Not started · 0 holdings on this device · No confirmed fills.')
    js=edit(js,'"2026-12-10"','todayISO()')
    js=edit(js,'if(!s){head.append(button("Set starting capital",setup));section.append(el("div","tp-muted","Enter your actual starting capital and then update net valuation. No simulated or retrospective profit."));return;}','if(!s){ledger.remove();return;}')
    js=edit(js,'    tile("Earned "+m.method','    if(m.days>=90)tile("Earned "+m.method')
    actual.write_text(js.replace('My Portfolio · Actual valuation','My Portfolio · Device records'))

GUARD="""
# NSE CMTR/71775. Regular sessions only. Unknown calendar years fail closed.
def trading_day(now):
    if now.weekday()>=5:
        return False
    if now.year==2026:
        holidays='01-15 01-26 03-03 03-26 03-31 04-03 04-14 05-01 05-28 06-26 09-14 10-02 10-20 11-10 11-24 12-25'.split()
    else:
        path=ROOT/f'nse-{now.year}.json'
        if not path.exists():
            return False
        holidays=json.loads(path.read_text())
        if not isinstance(holidays,list) or not holidays or not all(isinstance(x,str) and re.fullmatch(r'\\d\\d-\\d\\d',x) for x in holidays):
            return False
    return now.strftime('%m-%d') not in holidays

def market_open(now):
    return trading_day(now) and regular_hours(now)

def deliverable(event,now):
    if event.startswith('health:'):
        return False  # old queue entries have no quote timestamp
    if not event.startswith(('live:','report:')):
        return True
    if not market_open(now):
        return False
    fields=event.split(':')
    if event.startswith('report:') and now.timestamp()>=int(fields[2]):
        return False
    return -5<=now.timestamp()-int(fields[1])<=180
"""

def telegram(src):
    src=edit(src,'import IST, market_open','import IST, market_open as regular_hours')
    src=edit(src,'def read_feed(',GUARD+'\ndef read_feed(')
    src=edit(src,'if not event.startswith("live:") or time.time() - int(event.split(":")[1]) <= 180:', 'if deliverable(event,datetime.now(IST)) and not (key.startswith("alert:") and self.get("paused",False)):')
    src=edit(src,'and /pair again.\\n"+body','and /pair again.")'.rstrip(')'))
    src=edit(src,'def health_report(store, now, model, readings, notify):','def health_report(store, now, model, readings, notify, stamps):')
    src=edit(src,'notify(key, "\\n\\n".join(rows))','''until = now.replace(hour=start//60,minute=start%60,second=0,microsecond=0)+timedelta(minutes=5)
        oldest=min(stamps[s] for s in readings)
        notify(f"report:{oldest}:{int(until.timestamp())}:{key}", "\\n\\n".join(rows))''')
    src=edit(src,'    readings = {}','    readings = {}\n    stamps = {}')
    src=edit(src,'                readings[s] =','                stamps[s] = int(at.timestamp())\n                readings[s] =')
    src=edit(src,'health_report(store, now, model, readings, notify)','health_report(store, now, model, readings, notify, stamps)')
    src=edit(src,'        store.put("near","\\n".join(lines))','''        store.put("near","\\n".join(lines))
        store.put("near_stamp",min((int(datetime.fromisoformat(q["quoteAt"]).timestamp()) for q in qmap.values() if fresh_quote(q,now)),default=0))''')
    src=edit(src,'        return store.get("near") or','''        if not deliverable("live:"+str(store.get("near_stamp",0)),datetime.now(IST)):
            return "No fresh market readings"
        return store.get("near") or''')
    src=edit(src,'    last = store.get("last")','    if not trading_day(now):\n        return\n    last = store.get("last")')
    src=edit(src,'if deliverable(event,datetime.now(IST)) and not (key.startswith("alert:") and self.get("paused",False)):', 'if deliverable(event,datetime.now(IST)) and not (key.startswith("alert:") and event!="welcome" and not event.startswith("welcome:") and (self.get("paused",False) or not trading_day(datetime.now(IST)))):')
    return src

def install(undo=False):
    import trinity_deploy as d
    import trinity_fast as fast
    bot=d.OPS/'telegram/bot.py'
    pack=d.OPS/'trinity_fast.py'
    backup=d.OPS/'before-readiness-dec13'
    service='trinity-telegram.service'
    def restart():
        subprocess.run(['sudo','systemctl','restart',service],check=True)
        time.sleep(6)
        subprocess.run(['systemctl','is-active',service],check=True)
    def replace(file,raw):
        with tempfile.NamedTemporaryFile(dir=file.parent,delete=False) as temp:
            temp.write(raw)
        shutil.copymode(file,temp.name)
        os.replace(temp.name,file)
    with d.lock():
        d.require(Path(__file__).resolve()==d.OPS/'trinity_readiness.py','Run from operations')
        code=d.SCRIPT.read_text()
        d.require('trinity_continuation' not in code and 'from trinity_fast import pack' in code,'Unexpected publisher')
        d.require(not subprocess.check_output(['systemctl','show','trinity-refresh.service','-p','OnSuccess','--value']).strip(),'Review refresh dependencies')
        prior=d.CURRENT.resolve(strict=True)
        old={file:file.read_bytes() for file in (bot,pack)}
        if undo:
            new={file:(backup/file.name).read_bytes() for file in old}
            for file in old:
                d.require(old[file]==(backup/(file.name+'.installed')).read_bytes(),'Later edits detected')
        else:
            d.require(not backup.exists(),'Existing backup, review before repeating')
            d.require(hashlib.sha256(old[bot]).hexdigest()=='5ffe4d8b1091f772f3bc16b75f55915080118e7001d6d6d11ba69ed1c63d5cc9','Review bot version')
            new={bot:telegram(old[bot].decode()).encode(),
                 pack:edit(old[pack].decode(),'    return folder','    from trinity_readiness import dashboard\n    dashboard(stage)\n    return folder').encode()}
        for file in new:
            compile(new[file],str(file),'exec')
        d.require(d.verify_session(d.APP)==d.verify_session(prior),'Different active session')
        scope={'__name__':'preview','__file__':str(pack)}
        exec(compile(new[pack],str(pack),'exec'),scope)
        fast.pack=scope['pack']
        stage=d.create_release(d.APP)
        d.require(list(stage.glob('rs-*/0.js')),'Missing Phase 4 assets')
        for file in prior.iterdir():
            if file.is_file() and file.name not in ('rs_leadership.html','trinity_performance.js','trinity_actual_portfolio.js'):
                d.require(file.read_bytes()==(stage/file.name).read_bytes(),'Unrelated changes '+file.name)
        if not undo:
            backup.mkdir(mode=0o700)
            for file in old:
                (backup/file.name).write_bytes(old[file])
                (backup/(file.name+'.installed')).write_bytes(new[file])
        try:
            for file in new:
                replace(file,new[file])
            restart()
            d.publish(stage)
            d.require(d.CURRENT.resolve()==stage,'Publish failed')
        except BaseException:
            for file in old:
                replace(file,old[file])
            d.publish(prior)
            restart()
            raise
        print('Rolled back' if undo else 'Stage 1 published',stage)

if __name__=='__main__':
    if sys.argv[1:] not in (['--install'],['--rollback']):
        raise SystemExit('Use --install or --rollback')
    install(sys.argv[1]=='--rollback')
