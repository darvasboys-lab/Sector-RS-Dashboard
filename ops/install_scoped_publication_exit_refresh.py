"""Recover only verified prelaunch personal exit history and refresh the published TM V2 watchlist."""
import argparse, fcntl, hashlib, json, os, re, shutil, stat, subprocess, tempfile
from pathlib import Path

FEED_PATCH='''def legacy_purchase_history(root,cache,panel):
    # Dec 11 was the sole completed session before the Dec 14 V2 launch
    # relevant to this migration. Never add it to the prospective model.
    import io, zipfile, hashlib
    date="2026-12-11"
    if panel.get("date","")<"2026-12-14":return None
    archive=root/"trinity_data_vault/2026/12/2026-12-11.zip"
    try:
        with zipfile.ZipFile(archive) as z:
            m=json.loads(z.read("manifest.json"))
            if m["date"]!=date or set(z.namelist())!=set(m["sha256"])|{"manifest.json"}:return None
            if any(hashlib.sha256(z.read(n)).hexdigest()!=h for n,h in m["sha256"].items()):return None
            original=json.loads(z.read("strategy_panel.json"))
            if original.get("date")!=date or original.get("verified") is not True or any(original.get(k) for k in ("retained","preview","adjustedSymbols")):return None
            stocks=pd.read_csv(io.BytesIO(z.read("stocks.csv")),index_col="symbol")
        if not stocks.index.is_unique or not {"close","ema20","fresh"}.issubset(stocks.columns):return None
        marks={}
        c=cache["close"];t=pd.Timestamp(date)
        for symbol,p in original["prices"].items():
            if p.get("fresh") is not True or symbol not in stocks.index or symbol not in c or t not in c.index:continue
            row=stocks.loc[symbol]
            if str(row["fresh"]).lower()!="true":continue
            values=[float(row[k]) for k in ("close","ema20")]
            if not all(map(good,values)) or not good(c.at[t,symbol]):continue
            v=row.get("ema30");values.append(float(v) if good(v) else None)
            if not math.isclose(values[0],p.get("close",0),rel_tol=1e-6) or not math.isclose(values[1],p.get("ema20",0),rel_tol=1e-6):continue
            if not math.isclose(values[0],float(c.at[t,symbol]),rel_tol=1e-6):continue
            marks[symbol]=values
        return dict(date=date,marks=marks,source="checksum-verified point-in-time vault") if marks else None
    except (OSError,ValueError,KeyError,TypeError,zipfile.BadZipFile):
        return None

'''
def require(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):return p.read_bytes()
def replace(s,a,b):
    require(s.count(a)==1,"Unexpected source anchor: "+a[:100])
    return s.replace(a,b,1)
def jsread(raw):
    return json.loads(raw.decode("utf-8-sig").split("=",1)[1].strip().rstrip(";"))
def atomic(p,b,mode=None):
    if mode is None:mode=stat.S_IMODE(p.stat().st_mode)
    fd,tmp=tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),mode);f.write(b);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def switch(link,dest):
    with tempfile.TemporaryDirectory(dir=link.parent) as d:
        p=Path(d)/"pointer";p.symlink_to(dest);os.replace(p,link)
def base_transforms(source):
    feed=source["trinity_v2_feed.py"].decode()
    feed=replace(feed,"def update(cache,panel):",FEED_PATCH+"def update(cache,panel):")
    feed=replace(feed,"    if issue:data['retained']=True;data['refreshIssue']=issue","    data['legacyPurchaseHistory']=legacy_purchase_history(ROOT,cache,data)\n    if issue:data['retained']=True;data['refreshIssue']=issue")
    sig=source["trinity_v2_signal.js"].decode()
    sig=replace(sig,"    if(!sessions.length||sessions[0]!==h.bought||sessions.at(-1)!==data.date)return wait('Verified purchase-date history unavailable');\n    const rows=new Map((data.history?.[h.symbol]||[]).map(r=>[r[0],r]));",
'''    const rows=new Map((data.history?.[h.symbol]||[]).map(r=>[r[0],r]));
    const legacy=data.legacyPurchaseHistory;
    if(h.bought==="2026-12-11"&&legacy?.date===h.bought&&legacy.source==="checksum-verified point-in-time vault"&&sessions[0]==="2026-12-14"){
      const values=legacy.marks?.[h.symbol];
      if(Array.isArray(values)&&values.length===3&&good(values[0])&&good(values[1])&&(values[2]===null||good(values[2]))){sessions.unshift(h.bought);rows.set(h.bought,[h.bought,...values]);}
    }
    if(!sessions.length||sessions[0]!==h.bought||sessions.at(-1)!==data.date)return wait('Verified purchase-date history unavailable');''')
    # Keep the existing signal algorithm and model sessions unchanged.
    oldhash=sha(source["trinity_v2_signal.js"].replace(b"\r\n",b"\n").rstrip()+b"\n")
    newhash=sha(sig.encode().replace(b"\r\n",b"\n").rstrip()+b"\n")
    tel=replace(source["trinity_v2_telegram.py"].decode(),oldhash,newhash)
    q=source["trinity_v2_free_quotes.js"].decode()
    q=replace(q,'if(!selection){n.textContent="Active exit monitor unavailable / exit latched";n.dataset.tone="muted";if(!watchOnly)emaStates.delete(s);return;}',
'''if(!selection){
      const card=host.closest(".sg-card"),status=card?.querySelector(".sg-status"),note=status?.nextElementSibling?.textContent||"";
      const sold=!watchOnly&&status?.textContent.trim()==="SELL";
      n.textContent=sold?"EXIT LATCHED · "+note:note?"MONITOR UNAVAILABLE · "+note:"MONITOR UNAVAILABLE · waiting for verified history or account";
      n.dataset.tone=sold?"down":"muted";if(!watchOnly)emaStates.delete(s);return;}''')
    panel=source["trinity_v2_strategy_g_panel.js"].decode()
    panel=replace(panel,'#strategyGPanel .sg-recommendation-heading h2{margin:3px 0 0;font-size:20px}', '''#strategyGPanel .sg-recommendation-heading h2{margin:3px 0 0;font-size:20px}
#strategyGPanel .sg-fresh-header{display:flex;align-items:center;justify-content:space-between;gap:8px}
#strategyGPanel .sg-fresh-stamp{display:block;margin-top:5px;color:#64748b;font-size:11px;line-height:1.4}
#strategyGPanel .sg-fresh-refresh{flex:none;border:1px solid #d5e3da!important;background:#e5efe8!important;color:#24543e!important;border-radius:12px!important;padding:8px 10px!important;font-size:11px!important;font-weight:700!important}
#strategyGPanel .sg-fresh-refresh:disabled{opacity:.55}''')
    panel=replace(panel,'    function draw(){', '''    let freshRefreshBusy=false,freshRefreshNote="";
    const rankTime=v=>{const t=Date.parse(v);return Number.isFinite(t)?new Date(t).toLocaleString("en-GB",{timeZone:"Asia/Kolkata",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",hour12:false})+" IST":"";};
    async function hardFresh(){
      if(freshRefreshBusy)return;
      freshRefreshBusy=true;freshRefreshNote="Checking latest published ranking…";draw();
      try{
        const read=async(name,key)=>{
          const r=await fetch("./"+name+"?check="+Date.now(),{cache:"no-store",credentials:"same-origin",redirect:"error",signal:AbortSignal.timeout(15000)});
          if(!r.ok)throw Error("Feed unavailable");
          const raw=(await r.text()).trim(),prefix="window."+key+"=";
          if(!raw.startsWith(prefix))throw Error("Unexpected feed");
          return JSON.parse(raw.slice(prefix.length).replace(/;$/,""));
        };
        const [feed,status]=await Promise.all([read("trinity_v2_panel_data.js","STRATEGY_G_PANEL_DATA"),read("dashboard_update_status.js","DASHBOARD_UPDATE_STATUS")]);
        const result=window.trinityRecommendationEvidence?.chooseFresh(feed,status);
        if(!result?.valid||status.vault!=="VERIFIED"||feed.date!==status.target||feed.date<(window.STRATEGY_G_PANEL_DATA?.date||""))throw Error("Latest verified ranking not ready");
        if(feed.date!==window.STRATEGY_G_PANEL_DATA?.date){
          const url=new URL(location.href);url.searchParams.set("tmrefresh",String(Date.now()));location.replace(url.href);return;
        }
        // Same-session refresh: use the complete newly fetched feed and the exact
        // existing TM V2 distinct-sector selector. No independent live reranking.
        window.STRATEGY_G_PANEL_DATA=feed;window.DASHBOARD_UPDATE_STATUS=status;
        freshRefreshNote="Checked "+rankTime(new Date().toISOString())+" · "+result.picks.length+"/3 verified picks";
        window.trinityLiveQuotes?.refresh?.();
      }catch(e){freshRefreshNote="Refresh unavailable · showing saved ranking";}
      finally{freshRefreshBusy=false;draw();}
    }
    function draw(){''')
    panel=replace(panel,'''      if(count&&freshGrid.children.length){
        const title=el("div",undefined,"sg-recommendation-heading");
        title.append(el("span","TODAY'S MARKET WATCHLIST","sg-eyebrow"),el("h2","Fresh Recommendations"));
        section.append(title,freshGrid);
      }''','''      if(count){
        const title=el("div",undefined,"sg-recommendation-heading"),row=el("div",undefined,"sg-fresh-header"),label=el("div");
        label.append(el("span","TODAY'S MARKET WATCHLIST","sg-eyebrow"),el("h2","Fresh Recommendations"));
        const refresh=el("button",freshRefreshBusy?"Refreshing…":"↻ Hard refresh","sg-fresh-refresh");refresh.type="button";refresh.disabled=freshRefreshBusy;refresh.onclick=hardFresh;row.append(label,refresh);title.append(row);
        const stamp=update?.target===data.date?rankTime(update.checkedAt):"";
        title.append(el("small",(usable?"Verified ranking · ":"Saved / preview ranking · ")+(data.date||"Unavailable")+" · Market close 15:30 IST"+(stamp?" · Feed checked "+stamp:""),"sg-fresh-stamp"));
        if(freshRefreshNote){const note=el("small",freshRefreshNote,"sg-fresh-stamp");note.setAttribute("role","status");title.append(note);}
        if(!freshGrid.children.length)title.append(el("small","No qualifying recommendations in this feed.","sg-fresh-stamp"));
        section.append(title,freshGrid);
      }''')
    return {"trinity_v2_feed.py":feed.encode(),"trinity_v2_signal.js":sig.encode(),"trinity_v2_telegram.py":tel.encode(),"trinity_v2_free_quotes.js":q.encode(),"trinity_v2_strategy_g_panel.js":panel.encode()}

def transforms(source):
    # Support both the original release and a fully installed first-stage
    # recovery; never try to patch a partially migrated release blindly.
    sig=source["trinity_v2_signal.js"].decode()
    panel=source["trinity_v2_strategy_g_panel.js"].decode()
    complete=("legacyPurchaseHistory" in sig and "async function hardFresh()" in panel
              and "legacy_purchase_history" in source["trinity_v2_feed.py"].decode()
              and "MONITOR UNAVAILABLE ·" in source["trinity_v2_free_quotes.js"].decode())
    updated=dict(source) if complete else base_transforms(source)
    panel=updated["trinity_v2_strategy_g_panel.js"].decode()
    panel=replace(panel,'          const sig=signal(held,data,usable);','''          const sig=signal(held,data,usable);
          // Entry gain is a verified closing-price return, not today's CMP
          // change, actual fill P&L, or the intraday high.
          const entry=Number(sig.entry),last=data.prices?.[held.symbol]?.close;
          const gain=usable&&sig.label!=="WAIT"&&Number.isFinite(entry)&&entry>0&&Number.isFinite(last)&&last>0?100*(last/entry-1):null;
          card.dataset.exitPeriod=sig.label==="HOLD"&&[20,30].includes(sig.ema)?String(sig.ema):"";
          card.dataset.entryCloseGain=Number.isFinite(gain)?String(gain):"";
          card.dataset.exitActivation=sig.activation||"";''')
    panel=replace(panel,'                      el("div",display.note+" · Bought "+held.bought,"sg-meta"));',
'''                      el("div",display.note+" · Bought "+held.bought+(Number.isFinite(gain)?" · Verified close since entry "+(gain>0?"+":"")+gain.toFixed(2)+"% ("+data.date+")":""),"sg-meta"));''')
    old='''          if(status){const mini=el("span",status.textContent,"sg-mini-status "+(status.classList.contains("sg-sell")?"sg-mini-sell":status.classList.contains("sg-hold")?"sg-mini-hold":"sg-mini-wait"));mini.title=status.nextElementSibling?.textContent||"";sector?.append(mini);}'''
    new='''          if(status){
            const active=card.dataset.exitPeriod,gain=card.dataset.entryCloseGain,exit=status.textContent.trim()==="SELL",group=el("span",undefined,"sg-mini-exit-group");
            const mini=el("span",exit?"EXIT LATCHED":active?"EMA"+active:"WAIT","sg-mini-status "+(exit?"sg-mini-sell":active==="30"?"sg-mini-winner":active?"sg-mini-hold":"sg-mini-wait"));
            mini.title=(status.nextElementSibling?.textContent||"")+(active?" · Active closing exit EMA"+active:"");group.append(mini);
            if(gain!==""){
              const v=Number(gain),g=el("span","Entry "+(v>0?"+":"")+v.toFixed(2)+"%","sg-mini-entry-gain");
              g.dataset.tone=v>0?"up":v<0?"down":"flat";g.title="Verified closing gain since purchase-date reference; not today's return or actual fill P&L";group.prepend(g);
            }
            sector?.append(group);
          }'''
    panel=replace(panel,old,new)
    panel=replace(panel,'#strategyGPanel .sg-recommendation-heading h2{margin:3px 0 0;font-size:20px}', '''#strategyGPanel .sg-recommendation-heading h2{margin:3px 0 0;font-size:20px}
#strategyGPanel .sg-mini-exit-group{display:none}
@media(max-width:900px){
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-card[data-sg-mode=held] .sg-mini-exit-group{display:inline-flex;align-items:center;justify-content:flex-end;gap:5px;flex-wrap:wrap;min-width:0;text-align:right}
#strategyGPanel .sg-mini-entry-gain{font-size:10px;font-weight:650;white-space:nowrap;color:#64748b;font-variant-numeric:tabular-nums}
#strategyGPanel .sg-mini-entry-gain[data-tone=up]{color:#17663f}
#strategyGPanel .sg-mini-entry-gain[data-tone=down]{color:#a91d32}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-card .sg-mini-status.sg-mini-winner{background:#dceee6;color:#145b3d;white-space:nowrap}
}
''')
    updated["trinity_v2_strategy_g_panel.js"]=panel.encode()
    return updated

def quarantine(records,adjusted,ranked):
    # A revised name must be absent from every sealed ranking and the
    # current ranking. No stock is added or removed from ranked lists.
    if not records:return []
    used={r["symbol"] for record in records.values() for r in record["ranked"]}
    used.update(r["symbol"] for r in ranked)
    return sorted(set(adjusted)-used)

def scoped_transforms(source):
    updated=transforms(source)
    feed=updated["trinity_v2_feed.py"].decode()
    # Embed a standalone equivalent so normal future refreshes apply the same rule.
    helper='''def quarantine_unranked(records,adjusted,ranked):
    if not records:return []
    used={r["symbol"] for record in records.values() for r in record["ranked"]}
    used.update(r["symbol"] for r in ranked)
    return sorted(set(adjusted)-used)

'''
    feed=replace(feed,"def update(cache,panel):",helper+"def update(cache,panel):")
    feed=replace(feed,"    if adjusted: # Do not publish a continuous model over mixed price adjustment bases.",
'''    quarantined=quarantine_unranked(records,adjusted,data["ranked"])
    data["quarantinedSymbols"]=quarantined
    if adjusted-set(quarantined): # Never replay a model exposed to a revised historical basis.''')
    updated["trinity_v2_feed.py"]=feed.encode()
    sig=updated["trinity_v2_signal.js"].decode()
    sig=replace(sig,"      const r=rows.get(d);if(!r||!r.slice(1).every(good))return wait('Missing verified history: '+d);",
'''      const r=rows.get(d),legacyEntry=d===h.bought&&d==="2026-12-11"&&legacy?.date===d&&legacy.source==="checksum-verified point-in-time vault"&&r?.[3]===null;
      if(!r||r.length!==4||!(legacyEntry?good(r[1])&&good(r[2]):r.slice(1).every(good)))return wait('Missing verified history: '+d);''')
    # Correct the Telegram engine hash after the final signal change.
    oldhash=sha(updated["trinity_v2_signal.js"].replace(b"\r\n",b"\n").rstrip()+b"\n")
    newhash=sha(sig.encode().replace(b"\r\n",b"\n").rstrip()+b"\n")
    updated["trinity_v2_signal.js"]=sig.encode()
    tel=replace(updated["trinity_v2_telegram.py"].decode(),oldhash,newhash)
    tel=replace(tel,'or data.get("adjustedSymbols") or data.get("refreshIssue")','or (set(data.get("adjustedSymbols") or [])-set(data.get("quarantinedSymbols") or [])) or data.get("refreshIssue")')
    tel=replace(tel,'    p = data.get("prices", {}).get(symbol, {})','    if symbol in (data.get("adjustedSymbols") or []):return None\n    p = data.get("prices", {}).get(symbol, {})')
    updated["trinity_v2_telegram.py"]=tel.encode()
    p=updated["trinity_v2_strategy_g_panel.js"].decode()
    p=replace(p,'!data.adjustedSymbols?.length','!data.adjustedSymbols?.some(s=>!data.quarantinedSymbols?.includes(s))')
    p=replace(p,'!symbols.has(x.symbol)&&!sectors.has(x.sector)','!symbols.has(x.symbol)&&!sectors.has(x.sector)&&!data.adjustedSymbols?.includes(x.symbol)')
    updated["trinity_v2_strategy_g_panel.js"]=p.encode()
    q=updated["trinity_v2_free_quotes.js"].decode()
    q=replace(q,'data?.prelaunch||data?.adjustedSymbols?.length?null','data?.prelaunch||data?.adjustedSymbols?.includes(s)||data?.adjustedSymbols?.some(x=>!data.quarantinedSymbols?.includes(x))?null')
    q=replace(q,'!feed.adjustedSymbols?.length','!feed.adjustedSymbols?.includes(s)&&!feed.adjustedSymbols?.some(x=>!feed.quarantinedSymbols?.includes(x))')
    updated["trinity_v2_free_quotes.js"]=q.encode()
    fresh=source["trinity_v2_fresh_recommendations.js"].decode()
    fresh=replace(fresh,'!data.adjustedSymbols?.length','!data.adjustedSymbols?.some(s=>!data.quarantinedSymbols?.includes(s))')
    fresh=replace(fresh,'if (!r.symbol || !r.sector || symbols.has(r.symbol)','if (!r.symbol || !r.sector || data.adjustedSymbols?.includes(r.symbol) || symbols.has(r.symbol)')
    updated["trinity_v2_fresh_recommendations.js"]=fresh.encode()
    # Normal close accounting must never mark an affected stock. No ledger
    # writes are performed by this installer.
    ledger=source["trinity_ledger.py"].decode()
    ledger=replace(ledger,'and not any(panel.get(k) for k in ("retained","preview","prelaunch","adjustedSymbols","refreshIssue"))',
'''and not any(panel.get(k) for k in ("retained","preview","prelaunch","refreshIssue"))
            and not (set(panel.get("adjustedSymbols") or [])-set(panel.get("quarantinedSymbols") or []))''')
    ledger=replace(ledger,'if p.get("fresh") is True and SYMBOL.fullmatch(s):','if p.get("fresh") is True and SYMBOL.fullmatch(s) and s not in (panel.get("adjustedSymbols") or []):')
    updated["trinity_ledger.py"]=ledger.encode()
    release=source["ops/trinity_v2_release.py"].decode()
    release=replace(release,'not any(panel.get(k) for k in ("retained","adjustedSymbols","refreshIssue","preview"))',
'''not any(panel.get(k) for k in ("retained","refreshIssue","preview"))
          and set(panel.get("quarantinedSymbols") or [])==set(panel.get("adjustedSymbols") or [])
          and not set(panel.get("adjustedSymbols") or []) & {r["symbol"] for r in panel.get("ranked",[])}''')
    # Validate the historical quarantine against original ranking records each publication.
    release=replace(release,'        check(record.get("date")==date,"Missing V2 session seal")',
'''        check(record.get("date")==date,"Missing V2 session seal")
        check(not set(panel.get("quarantinedSymbols") or []) & {r["symbol"] for r in record["ranked"]},
              "Quarantined symbol was ranked in sealed history")''')
    updated["ops/trinity_v2_release.py"]=release.encode()
    return updated

def sealed_panel_and_records(app,panel):
    import zipfile
    sessions=panel.get("sessions") or []
    require(sessions and sessions==sorted(set(sessions)) and sessions[-1]==panel["date"],"Invalid session sequence")
    records={}
    for day in sessions:
        path=app/"trinity_data_vault"/day[:4]/day[5:7]/(day+".zip")
        with zipfile.ZipFile(path) as z:
            m=json.loads(z.read("manifest.json"))
            require(m["date"]==day and m.get("strategy")==panel["strategy"] and set(z.namelist())==set(m["sha256"])|{"manifest.json"},"Vault provenance mismatch "+day)
            require(all(sha(z.read(n))==h for n,h in m["sha256"].items()),"Vault integrity failure "+day)
            name="trinity_v2_signals/"+day+".json"
            require(name in m["sha256"],"Missing archived ranking record "+day)
            raw=z.read(name)
            require(raw==read(app/name),"Archived ranking record differs "+day)
            records[day]=json.loads(raw)
            if day==panel["date"]:
                old=json.loads(z.read("strategy_panel.json"))
                require(all(panel.get(k)==old.get(k) for k in ("strategy","date","ranked","prices","sessions","history","adjustedSymbols")),"Current panel differs from sealed archive")
    return records

def main():
    p=argparse.ArgumentParser();p.add_argument("--apply",action="store_true");args=p.parse_args()
    os.umask(0o077)
    os.environ["PATH"]=str(Path.home()/"Trinity/v2/bin")+os.pathsep+os.environ.get("PATH","")
    base=Path.home()/"Trinity/v2";active=base/"current";app=(active/"app").resolve()
    web=Path("/var/www/trinity-live");live=web/"current";site=live.resolve()
    manifest=app/"ops/v2-release.json";webrec=app.parent/"web.json";published=app.parent/"published.json"
    require(os.getuid()!=0 and active.is_symlink() and live.is_symlink() and app.is_relative_to(base.resolve()) and site.parent==web and site.name.startswith("release-tmv2-"),"Unexpected active release")
    with (base/"release.lock").open("a") as lock,tempfile.TemporaryDirectory(dir=base) as td:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(subprocess.run(["systemctl","is-active","--quiet","trinity-refresh.service"]).returncode!=0,"Refresh active; retry after completion")
        meta=json.loads(read(manifest));original=read(manifest)
        for name,d in meta["files"].items():
            f=app/name;require(f.resolve().is_relative_to(app) and not f.is_symlink() and sha(read(f))==d,"Source checksum mismatch: "+name)
        names=["trinity_v2_feed.py","trinity_v2_signal.js","trinity_v2_telegram.py","trinity_v2_free_quotes.js","trinity_v2_strategy_g_panel.js","trinity_v2_fresh_recommendations.js","trinity_ledger.py","ops/trinity_v2_release.py"]
        src={n:read(app/n) for n in names};updated=scoped_transforms(src)
        for n in names:
            require(n in meta["files"],"Untracked runtime: "+n)
            if n.endswith(".py"):compile(updated[n],n,"exec")
            else:
                f=Path(td)/n;f.write_bytes(updated[n]);subprocess.run(["node","--check",str(f)],check=True)
        panelname="trinity_v2_panel_data.js";rawpanel=read(app/panelname);panel=jsread(rawpanel)
        livepanel=jsread(read(site/panelname))
        status=jsread(read(app/"dashboard_update_status.js"))
        require(panel.get("verified") is True and not any(panel.get(k) for k in ("retained","prelaunch","refreshIssue","preview")) and panel.get("strategy")=="trinity-v2-rs40-ema30-075" and status.get("target")==panel.get("date") and status.get("state")=="CURRENT" and status.get("vault")=="VERIFIED","Current source data not verified")
        require(livepanel.get("date","")<=panel["date"],"Refusing older source than published website")
        records=sealed_panel_and_records(app,panel)
        adjusted=set(panel.get("adjustedSymbols") or [])
        quarantined=quarantine(records,adjusted,panel["ranked"])
        require(adjusted==set(quarantined),"At least one revised name was ranked; manual reconciliation required")
        panel["quarantinedSymbols"]=quarantined
        import sys
        sys.path.insert(0,str(app))
        import trinity_v2_feed as tm
        rows,issue=tm.replay(records,panel["sessions"])
        require(not issue and rows and rows[-1][0]==panel["date"] and not any(adjusted & set(row[2]) for row in rows),"Model affected or incomplete")
        # Rebuild model performance only from the unmodified archived records.
        perfname="trinity_v2_performance_data.js"
        rawperf=read(app/perfname)
        tm.PERF=Path(td)/perfname
        tm.publish_model(records,panel["sessions"],panel["date"])
        newperf=read(tm.PERF)
        require(jsread(newperf).get("complete") is True and jsread(newperf)["rows"]==rows,"Incomplete unchanged-model replay")
        print("PASS: sealed daily records, unranked quarantine",quarantined,"model replay",rows[-1],flush=True)
        # Use point-in-time EMA30 directly from the checksum-protected stock CSV.
        import pandas as pd, math, numpy as np
        ns=dict(pd=pd,math=math,np=np,json=json,good=lambda v:isinstance(v,(int,float,np.number)) and math.isfinite(v) and v>0)
        exec(FEED_PATCH,ns)
        legacy=ns["legacy_purchase_history"](app,pd.read_pickle(app/"prices_hlc.pkl"),panel)
        require(legacy and all(s in legacy["marks"] for s in ["SBC","SAILIFE","SANSERA"]),"Legacy archive missing matched fresh purchase close / EMA20; no changes applied")
        panel["legacyPurchaseHistory"]=legacy
        newpanel=("window.STRATEGY_G_PANEL_DATA="+json.dumps(panel,ensure_ascii=True,allow_nan=False)+";").encode()
        # Compare real holdings using the recovered archive, and assert model
        # results are unchanged on original vs augmented inputs.
        code="""const fs=require('fs'),assert=require('node:assert/strict');const [oldPath,newPath]=process.argv.slice(1),old=require(oldPath),next=require(newPath),[before,after]=JSON.parse(fs.readFileSync(0,'utf8'));
for(const s of ['SBC','SAILIFE','SANSERA']){
 const h={symbol:s,bought:'2026-12-11'},r=next.signal(h,after,true);
 console.log(s,JSON.stringify(r));assert.notEqual(r.label,'WAIT');
 const model={symbol:s,bought:'2026-12-14'};assert.deepEqual(old.signal(model,before,true),next.signal(model,after,true));
}
const damaged={...after,legacyPurchaseHistory:null};assert.equal(next.signal({symbol:'SBC',bought:'2026-12-11'},damaged,true).label,'WAIT');
const synthetic={date:'2026-12-16',sessions:['2026-12-14','2026-12-15','2026-12-16'],prices:{A:{fresh:true}},history:{A:[['2026-12-14',100,95,90],['2026-12-15',108,106,99],['2026-12-16',103,105,100]]}};
const h={symbol:'A',bought:'2026-12-14'};
assert.equal(next.signal(h,synthetic,true).ema,30);
assert.equal(next.signal(h,synthetic,true).label,'HOLD');
synthetic.history.A[2][1]=99;assert.equal(next.signal(h,synthetic,true).label,'SELL');
const normal={...synthetic,date:'2026-12-14',sessions:['2026-12-14']};assert.equal(next.signal(h,normal,true).ema,20);
console.log('PASS: actual archived readings; model unchanged; EMA30 permanent switch and closing breakdown; new holding EMA20');"""
        subprocess.run(["node","-e",code,str(app/"trinity_v2_signal.js"),str(Path(td)/"trinity_v2_signal.js")],input=json.dumps([jsread(rawpanel),panel]),text=True,check=True)
        pub={panelname:newpanel,perfname:newperf}
        for n in ["trinity_v2_signal.js","trinity_v2_free_quotes.js","trinity_v2_strategy_g_panel.js","trinity_v2_fresh_recommendations.js"]:
            old=read(site/n)
            if n=="trinity_v2_free_quotes.js":
                local=b'location.origin==="http://127.0.0.1:8765"'
                matches=re.findall(rb'location\.origin==="https://[A-Za-z0-9.-]+(?::[0-9]+)?"',old)
                require(len(matches)==1 and src[n].count(local)==1 and updated[n].count(local)==1 and old==src[n].replace(local,matches[0]),"Unexpected quote client origin or local patch")
                pub[n]=updated[n].replace(local,matches[0])
            else:
                require(old==src[n],"Unexpected local website change: "+n);pub[n]=updated[n]
        # Preserve active Telegram compact overlay and its source-integrity gate.
        cmd=subprocess.check_output(["systemctl","show","trinity-telegram.service","-p","ExecStart","--value"],text=True)
        overlay=None;overlay_old=None;overlay_new=None
        paths=re.findall(r"(/[A-Za-z0-9_./-]+/telegram-compact/compact-[A-Za-z0-9_-]+\.py)",cmd)
        if paths:
            require(len(set(paths))==1,"Ambiguous Telegram overlay")
            overlay=Path(paths[0]);require(overlay.resolve().is_relative_to(base.resolve()) and overlay.is_file() and not overlay.is_symlink(),"Unsafe overlay")
            overlay_old=read(overlay);oldh=sha(src["trinity_v2_telegram.py"]);newh=sha(updated["trinity_v2_telegram.py"])
            overlay_new=replace(overlay_old.decode(),'"'+oldh+'"','"'+newh+'"').encode()
            compile(overlay_new,str(overlay),"exec")
        else:
            require("trinity_v2_telegram.py" in cmd,"Unrecognized Telegram launch configuration; no changes")
        print("PASS: archive, JS syntax, model invariant, source manifests and active Telegram configuration",flush=True)
        if not args.apply:return
        require(not any(f.is_symlink() for f in site.rglob("*")),"Unexpected site symlink")
        size=sum(f.stat().st_size for f in site.rglob("*") if f.is_file())
        require(shutil.disk_usage(web).free>size+256*1024**2,"Insufficient website backup space")
        backup=Path(tempfile.mkdtemp(dir=base,prefix="scoped-publish-exit-backup-"))
        src[panelname]=rawpanel;updated[panelname]=newpanel
        src[perfname]=rawperf;updated[perfname]=newperf
        for n,v in src.items():
            (backup/n).parent.mkdir(parents=True,exist_ok=True);(backup/n).write_bytes(v)
        (backup/"v2-release.json").write_bytes(original)
        if overlay:(backup/"telegram-overlay.py").write_bytes(overlay_old)
        priorrec=read(webrec);priorpub=read(published)
        (backup/"web.json").write_bytes(priorrec);(backup/"published.json").write_bytes(priorpub);(backup/"previous-site.txt").write_text(str(site)+"\n")
        candidate=Path(tempfile.mkdtemp(dir=web,prefix="release-tmv2-"));switched=False;restart=False
        try:
            for n,v in updated.items():
                atomic(app/n,v)
                if n in meta["files"]:meta["files"][n]=sha(v)
            atomic(manifest,(json.dumps(meta,indent=2)+"\n").encode())
            if overlay:
                atomic(overlay,overlay_new)
                subprocess.run([str(Path.home()/"Trinity/.venv311/bin/python"),"-B",str(overlay),"--check"],check=True,timeout=90)
            subprocess.run([str(Path.home()/"Trinity/.venv311/bin/python"),"-B",str(app/"ops/trinity_v2_release.py"),"verify"],check=True)
            # Stage all current-session assets with the native release builder.
            # Preserve only the old public HTML and local additions, never old dated feeds.
            import importlib.util
            os.environ["TRINITY_CALENDAR_DIR"]=str(base/"calendar")
            if b'content="server-v2-auth"' in read(site/"rs_leadership.html"):
                os.environ["TRINITY_TWO_USER"]="1"
                os.environ["TRINITY_AUTH_DIR"]=str(base/"auth")
                os.environ["TRINITY_ACCOUNTS_DIR"]=str(base/"accounts")
            sys.path.insert(0,str(app/"ops"))
            spec=importlib.util.spec_from_file_location("trinity_staged_release",app/"ops/trinity_v2_release.py")
            release=importlib.util.module_from_spec(spec);spec.loader.exec_module(release)
            origin,_=release.config()
            day=release.build_site(app,candidate,origin,release.datetime.now(release.IST))
            release.verify_seal(app,day)
            require(day==panel["date"] and all(read(candidate/n)==v for n,v in pub.items()),"Staged current asset mismatch")
            # HTML may contain the locally installed Executor tab. It is
            # already the authenticated public template, so preserve it byte-for-byte.
            require(b'content="server-v2-auth"' in read(site/"rs_leadership.html") or b'content="server-v2"' in read(site/"rs_leadership.html"),"Unexpected public auth template")
            oldhtml=read(site/"rs_leadership.html")
            newhtml=read(candidate/"rs_leadership.html")
            oldrs=re.findall(rb'<script src="(rs-[a-f0-9]{20}/0\.js)"></script>',oldhtml)
            newrs=re.findall(rb'<script src="(rs-[a-f0-9]{20}/0\.js)"></script>',newhtml)
            require(len(oldrs)==len(newrs)==1 and (candidate/newrs[0].decode()).is_file(),"Cannot reconcile packed RS assets")
            oldhtml=oldhtml.replace(oldrs[0],newrs[0],1)
            atomic(candidate/"rs_leadership.html",oldhtml)
            # Preserve existing non-generated public local extras only (not
            # older RS chunks, price-chart generations or strategy data).
            for f in site.iterdir():
                if f.is_file() and not (candidate/f.name).exists() and f.name not in release.ASSETS:
                    require(f.suffix in (".js",".css",".html",".png",".svg",".ico",".webp",".jpg"),"Unexpected local public asset "+f.name)
                    shutil.copy2(f,candidate/f.name)
            for f in site.iterdir():
                if f.is_dir() and not (candidate/f.name).exists() and not (f.name=="price_chart_cache" or re.fullmatch(r"rs-[a-f0-9]{20}",f.name)):
                    require(f.name.startswith(("executor","trinity-executor")),"Unexpected local public directory "+f.name)
                    shutil.copytree(f,candidate/f.name)
            from urllib.parse import urlsplit
            for tag in re.findall(r'<(?:script|link)\b[^>]*?\b(?:src|href)="([^"]+)"',oldhtml.decode("utf-8-sig")):
                u=urlsplit(tag)
                if not u.scheme and not u.netloc and not u.path.startswith("/"):
                    require((candidate/u.path).is_file(),"Missing referenced public asset "+u.path)
            rec=json.loads(priorrec);rec.update(site=str(candidate),day=day,files=release.files(candidate))
            atomic(webrec,json.dumps(rec,sort_keys=True).encode())
            records=json.loads(priorpub)
            for n in [site.name,candidate.name]:
                if n not in records:records.append(n)
            atomic(published,json.dumps(records).encode())
            release.check_stage(app.parent)
            switch(live,candidate);switched=True
            require(all(read(live/n)==v for n,v in pub.items()),"Live asset mismatch")
            release.probe(origin,account=True)
            restart=True
            subprocess.run(["sudo","systemctl","restart","trinity-telegram.service"],check=True)
            subprocess.run(["systemctl","is-active","--quiet","trinity-telegram.service"],check=True)
        except BaseException:
            if switched:switch(live,site)
            for n,v in src.items():atomic(app/n,v)
            atomic(manifest,original);atomic(webrec,priorrec);atomic(published,priorpub)
            if overlay:atomic(overlay,overlay_old)
            shutil.rmtree(candidate)
            if restart:subprocess.run(["sudo","systemctl","restart","trinity-telegram.service"],check=True)
            raise
        print("SUCCESS: current verified feed, scoped quarantine, EMA badges and Fresh Recommendations published. Backup:",backup,flush=True)
        print("No portfolio writes, no broker orders, no ranking or model changes. Reload browser.")
if __name__=="__main__":main()
