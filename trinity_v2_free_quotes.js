/* Display-only free quote service. No strategy calculations are modified. */
(()=>{
  // Visual ranking only. Keep DOM order (slot identity, trade controls and saved dimensions).
  function rankDaily(values){
    return values.map((v,i)=>({i,v:Number.isFinite(v)?v:-Infinity}))
      .sort((a,b)=>a.v===b.v?a.i-b.i:a.v>b.v?-1:1).map(x=>x.i);
  }
  function livePulse(open,enabled,received,now=Date.now()){
    const ist=new Date(now+330*60000),minute=ist.getUTCHours()*60+ist.getUTCMinutes();
    return open===true&&enabled===true&&Number.isFinite(received)&&now>=received&&now-received<=120000&&minute>=555&&minute<930;
  }
  if(typeof module!=="undefined"&&module.exports){module.exports={rankDaily,livePulse};return;}
  const LOCAL=location.origin==="http://127.0.0.1:8765";
  const keys=["SectorRS.trinityV2.actualPortfolio.v1","SectorRS.trinityV2.strategyG.v1","SectorRS.myWatchlist.v1","SectorRS.watchTracking.v1","SectorRS.fixedWatchlistMin.v1","SectorRS.watchlistCollapsed.v1","SectorRS.boxOrder.v1","SectorRS.threeGemsLayout.v1","SectorRS.topBarLayout.v1"];
  if(window.trinityLedger?.enabled)keys.splice(0,2);
  const pref=window.trinityLedger?.preferenceKey;
  if(pref)keys.splice(0,keys.length-2);
  const storageKey=k=>pref?pref(k):k;
  const el=(tag,txt,cls)=>{const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n};
  const money=v=>v.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2});
  const pct=v=>Number.isFinite(v)?(v>0?"+":"")+v.toFixed(2)+"%":"—";
  const symbols=()=>[...new Set([...document.querySelectorAll("#strategyGPanel .sg-link")].map(n=>n.textContent.trim()).filter(s=>/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(s)))];
  const freshSymbols=()=>window.trinityRecommendationEvidence?.chooseFresh(window.STRATEGY_G_PANEL_DATA,window.DASHBOARD_UPDATE_STATUS).picks.map(x=>x.r.symbol)||[];
  const requestedSymbols=()=>[...new Set(["INDEX:NIFTY50",...symbols(),...freshSymbols()])].filter(s=>s==="INDEX:NIFTY50"||/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(s));
  function batches(items){const out=[];for(let i=0;i<items.length;i+=4)out.push(items.slice(i,i+4));return out;}
  let quotes={},opened=false,enabled=true,busy=false,configured=false,status=null,lastError="",marketReceived=0;
  const emaStates=new Map();let audio=null,sound=false,soundButton=null;
  function beep(){
    if(!sound||!audio||audio.state!=="running")return;
    try{const now=audio.currentTime;for(const [i,f] of [880,660,880].entries()){const o=audio.createOscillator(),g=audio.createGain(),t=now+i*.17;o.type="sine";o.frequency.value=f;g.gain.setValueAtTime(.0001,t);g.gain.exponentialRampToValueAtTime(.18,t+.025);g.gain.exponentialRampToValueAtTime(.0001,t+.14);o.connect(g);g.connect(audio.destination);o.start(t);o.stop(t+.15);}}catch(_){}
  }
  async function toggleSound(){
    if(sound){sound=false;soundButton.textContent="Enable EMA alerts";soundButton.setAttribute("aria-pressed","false");return;}
    try{const AC=window.AudioContext||window.webkitAudioContext;if(!AC)throw Error();audio=audio||new AC();await audio.resume();sound=audio.state==="running";soundButton.textContent=sound?"EMA alerts ON":"Enable EMA alerts";soundButton.setAttribute("aria-pressed",String(sound));if(sound)beep();}catch(_){sound=false;soundButton.textContent="Audio unavailable";}
  }
  function quote(s){const q=quotes[s],age=q?(Date.now()-Date.parse(q.quoteAt))/1000:Infinity;return enabled&&q&&Number.isFinite(q.price)&&q.price>0&&age>=-5&&age<=(opened?180:7*86400)?q:null;}
  const time=q=>new Date(q.quoteAt).toLocaleString("en-GB",{timeZone:"Asia/Kolkata",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",hour12:false})+" IST";
  const source=q=>q.source==="Google Finance"?"Google Finance":"Yahoo Finance";
  function renderMonitor(host,s,q,watchOnly=false){
    let n=host.querySelector(".tm-ema-monitor");if(!n){n=el("div",undefined,"tm-ema-monitor");host.append(n);}
    const data=window.STRATEGY_G_PANEL_DATA;
    const selection=data?.prelaunch||data?.adjustedSymbols?.length?null:watchOnly?{data,period:20}:window.trinityLedger?.enabled?
      window.trinityLedger.monitor(s,data):window.trinityV2Signal.monitorData(s,data);
    if(!selection){n.textContent="Active exit monitor unavailable / exit latched";n.dataset.tone="muted";if(!watchOnly)emaStates.delete(s);return;}
    const period=selection.period, labelEma="EMA"+period;
    const result=trinityEmaMonitor.evaluate(s,q,selection.data,window.DASHBOARD_UPDATE_STATUS,opened&&!lastError&&enabled);
    const projected=trinityEmaMonitor.project(s,q,selection.data,window.DASHBOARD_UPDATE_STATUS,opened);
    result.label=result.label.replaceAll("EMA20",labelEma);projected.label=projected.label.replaceAll("EMA20",labelEma);
    n.dataset.tone=result.tone;
    const label=el("span",result.label,"tm-ema-label"),head=el("div",undefined,"tm-ema-head");head.append(label);
    if(Number.isFinite(result.distance))head.append(el("strong",pct(result.distance)));
    n.replaceChildren(head);
    if(Number.isFinite(result.distance)){
      const track=el("div",undefined,"tm-ema-track"),fill=el("div",undefined,"tm-ema-fill");fill.style.width=Math.min(100,Math.abs(result.distance)*20)+"%";track.append(fill);n.append(track);
      n.append(el("small","vs "+labelEma+" ₹"+money(result.ema)+" · "+result.reference,"tm-ema-note"));
    }
    const live=el("div",undefined,"tm-ema-head");
    live.append(el("span",projected.label,"tm-ema-label"));
    if(Number.isFinite(projected.ema))live.append(el("strong","₹"+money(projected.ema)));
    if(result.label!==projected.label||Number.isFinite(projected.ema))n.append(live);
    if(Number.isFinite(projected.distance))n.append(el("small",pct(projected.distance)+" vs "+(projected.confirmed?"confirmed":"provisional")+" "+labelEma+" · "+projected.session,"tm-ema-note"));
    if(watchOnly)return;
    const old=emaStates.get(s);const transition=trinityEmaMonitor.crossing(old?.period===period?old:null,result);
    if(transition.next)emaStates.set(s,{...transition.next,period});else emaStates.delete(s);
    if(transition.alert)beep();
    n.title="Includes provisional active daily EMA updated from CMP. Sound alert uses the last confirmed active EMA; delayed quotes suppress alerts. Neither live reading is a confirmed sell signal.";
  }
  function render(){
    const site=document.getElementById("tmSite");if(site)site.dataset.marketPulse=String(livePulse(opened,LOCAL&&enabled&&!lastError,marketReceived));
    const q=quote("INDEX:NIFTY50"),saved=trinityMarketHeader.savedNifty(window.MARKET_INDEX_DATA),shown=q||saved;
    document.getElementById("tmNiftyPrice").textContent=shown?money(shown.price):"—";
    const c=document.getElementById("tmNiftyChange");c.textContent=pct(shown?.changePct);c.dataset.tone=shown?.changePct>0?"up":shown?.changePct<0?"down":"flat";
    document.getElementById("tmNiftyMode").textContent=q?"CMP":saved?"CLOSE":"CMP";
    document.getElementById("tmNiftyDate").textContent=q?source(q)+" · "+time(q):saved?"Saved NSE close · "+saved.date:"Quote unavailable";
    const rows=[],heldCards=[],feed=window.STRATEGY_G_PANEL_DATA,math=window.trinityGemReturns;
    const basket=document.querySelector("#strategyGPanel .sg-basket");
    document.querySelectorAll("#strategyGPanel .sg-card").forEach(card=>{
      const s=card.querySelector(".sg-link")?.textContent.trim(),host=card.querySelector(".sg-price");if(!s||!host)return;
      let n=host.querySelector(".fy-card-quote");if(!n){n=el("div",undefined,"fy-card-quote");host.append(n);}
      const q=quote(s);
      n.replaceChildren(el("span",q?"CMP ₹"+money(q.price):"CMP —"),el("strong",pct(q?.changePct),q?.changePct>0?"fy-up":q?.changePct<0?"fy-down":""),el("small",q?source(q)+" · "+time(q):!enabled?"Paused":!LOCAL?"Open local free quote dashboard":"Quote unavailable · daily close above","fy-received"));
      n.title="Indicative latest available quote only; daily close and EMA20 are unchanged.";
      const mobileCmp=card.querySelector(".sg-mobile-cmp");
      const mark=math&&feed?.verified&&!feed.retained&&!feed.adjustedSymbols?.length?math.dailyMark(feed.prices?.[s],q,feed.date,opened):null;
      if(mobileCmp){
        const change=el("strong",pct(mark?.pct),"sg-inline-return");change.dataset.tone=mark?.pct>0?"up":mark?.pct<0?"down":"flat";
        mobileCmp.replaceChildren(el("span",q?"₹"+money(q.price):"CMP —"),change);
        mobileCmp.title=q?source(q)+" · "+time(q)+" · Daily return versus verified prior close":"Live price unavailable";
        mobileCmp.setAttribute("aria-label",q?"Current market price "+money(q.price)+" rupees, daily return "+pct(mark?.pct):"Current market price unavailable");
      }
      const live=card.querySelector(".sg-live-return");
      if(live){live.textContent=pct(mark?.pct);live.dataset.tone=mark?.pct>0?"up":mark?.pct<0?"down":"flat";live.title=mark?"Session "+mark.session+" · "+time(q)+" · versus verified prior close":"Current session return unavailable";}
      const mode=card.dataset.sgMode;
      if(mode==="held"&&card.parentElement?.matches("#strategyGPanel > .sg-grid:not(.sg-fresh-grid)"))heldCards.push({card,pct:mark?.pct});
      if(mode===basket?.dataset.mode)rows.push({mark,quantity:Number(card.dataset.sgQuantity)});
      renderMonitor(host,s,q,mode==="fresh");
    });
    rankDaily(heldCards.map(x=>x.pct)).forEach((i,rank)=>heldCards[i].card.style.setProperty("--sg-today-order",String(rank)));
    if(basket&&math){
      const result=math.basketMark(rows,basket.dataset.mode==="held"),value=basket.querySelector(".sg-basket-value"),note=basket.querySelector(".sg-basket-note");
      const complete=basket.dataset.ready==="true"&&Number.isFinite(result.pct)&&(basket.dataset.mode==="held"||rows.length===3);
      basket.dataset.complete=String(complete);
      value.textContent=complete?pct(result.pct):"—";
      value.dataset.tone=complete&&result.pct>0?"up":complete&&result.pct<0?"down":"flat";
      note.textContent=complete?(opened?"Live":"Last session")+" · "+(basket.dataset.mode==="held"?(result.weighted?"value-weighted":"indicative equal-weight"):"equal-weight")+" · "+time({quoteAt:result.t}):basket.dataset.ready!=="true"?"Waiting for verified portfolio / close":result.count+"/"+(basket.dataset.mode==="held"?rows.length:3)+" quotes available";
      basket.title="Current stocks' session price movement only; excludes cash, charges and realized P&L; not return since purchase.";
    }
    const active=new Set(symbols());for(const s of emaStates.keys())if(!active.has(s))emaStates.delete(s);
    const requested=requestedSymbols(),visible=Object.fromEntries(requested.map(s=>[s,quote(s)]).filter(x=>x[1]));
    if(status){const n=Object.keys(visible).length;status.textContent=!LOCAL?"Free quotes · local server required":!enabled?"Free quotes · paused":lastError?lastError:"Quotes "+n+"/"+requested.length+" · "+(configured?"Google → Yahoo":"Yahoo");status.dataset.tone=n&&!lastError?"ok":"muted";}
    document.dispatchEvent(new CustomEvent("sectorrs:live-quotes",{detail:{requested,quotes:visible,marketOpen:opened,enabled:LOCAL&&enabled,error:lastError}}));
  }
  async function tick(){
    if(!LOCAL||!enabled||busy)return;
    busy=true;
    let failures=0,success=0;
    try{
      for(const requested of batches(requestedSymbols())){
        if(!enabled)break;
        try{
          const r=await fetch("/api/free-quotes?"+new URLSearchParams({symbols:requested.join(",")}),{cache:"no-store",signal:AbortSignal.timeout(45000)});
          if(!r.ok)throw Error();
          const b=await r.json();
          if(!enabled)return;
          for(const s of requested){if(b.quotes?.[s])quotes[s]=b.quotes[s];else delete quotes[s];}
          opened=b.marketOpen===true;marketReceived=Date.now();configured=b.googleConfigured===true;success++;
        }catch(_){failures++;for(const s of requested)delete quotes[s];}
        lastError=failures?(success?"Some quotes unavailable · retrying":"Quote connection unavailable · retrying"):"";
        render();
      }
    }finally{busy=false;render();}
  }
  window.trinityLiveQuotes={refresh:tick,render};
  function mount(){
    const bar=document.querySelector(".top-bar");if(!bar)return;
    const sortStyle=el("style",`@media(max-width:900px){body[data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) > .sg-grid:not(.sg-fresh-grid) > .sg-card[data-sg-mode=held]{order:var(--sg-today-order,0)}}`);document.head.append(sortStyle);
    const box=el("div");box.id="fyToolbar"; // preserve existing saved top-bar slot
    status=el("span","Free quotes · checking","fy-connection-status");
    const refresh=el("button","Refresh quotes"),pause=el("button","Pause quotes"),exp=el("button","Export browser settings"),imp=el("button","Import browser settings"),file=el("input");file.type="file";file.hidden=true;file.accept=".json,application/json";
    refresh.onclick=()=>tick();
    pause.onclick=()=>{enabled=!enabled;emaStates.clear();pause.textContent=enabled?"Pause quotes":"Resume quotes";if(enabled)tick();else render();};
    exp.onclick=()=>{try{const values={};for(const k of keys){const v=localStorage.getItem(storageKey(k));if(v!==null)values[k]=v;}const a=el("a");const url=URL.createObjectURL(new Blob([JSON.stringify({version:1,values},null,2)],{type:"application/json"}));a.href=url;a.download="SectorRS-browser-settings.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);}catch(_){alert("Browser settings unavailable.");}};
    imp.onclick=()=>file.click();file.onchange=async()=>{try{const f=file.files[0];if(!f||f.size>1000000)return;const d=JSON.parse(await f.text());if(d.version!==1||!d.values)throw Error();if(!confirm("Replace selected browser settings?"))return;for(const k of keys)if(typeof d.values[k]==="string")localStorage.setItem(storageKey(k),d.values[k]);location.reload();}catch(_){alert("Invalid browser settings file.");}};
    soundButton=el("button","Enable EMA alerts");soundButton.type="button";soundButton.setAttribute("aria-pressed","false");soundButton.onclick=toggleSound;soundButton.title="Enable audio in this tab; a test tone plays. Browser may require enabling again after reload.";
    // Keep primary quote actions visible; secondary actions move into settings.
    for(const action of [pause,exp,imp])action.dataset.tmMenuAction="true";
    refresh.textContent="↻";refresh.title="Refresh quotes";refresh.setAttribute("aria-label","Refresh quotes");
    refresh.className="tm-quote-refresh";soundButton.className="tm-quote-alert";
    const vault=el("button","Update Data Vault","tm-vault-button"),vaultNote=el("span","Archive · checking","tm-vault-note");
    vault.type="button";vault.title="Refresh completed-session data and save a verified research archive";
    vaultNote.setAttribute("role","status");vaultNote.setAttribute("aria-live","polite");
    let vaultBusy=false,vaultPending=false,reloaded=false;
    async function vaultPoll(start=false){
      if(!LOCAL||vaultBusy||window.trinityLedger?.enabled)return;
      vaultBusy=true;
      if(start){vault.disabled=true;vault.textContent="Updating…";vaultNote.textContent="Starting archive update…";vaultPending=true;reloaded=false;}
      try{
        const r=await fetch(start?"/api/vault/update":"/api/vault/status",start?{method:"POST",headers:{"X-Trinity-Action":"update-vault"},cache:"no-store"}:{cache:"no-store"});
        if(!r.ok)throw Error();
        const v=await r.json(),running=v.state==="running";
        vault.disabled=running;vault.textContent=running?"Updating…":"Update Data Vault";
        vaultNote.dataset.tone=v.state==="error"?"error":running?"busy":v.latest?"ok":"muted";
        const last=v.latest?"Archive · "+v.latest.date:"No archive yet";
        vaultNote.textContent=running?v.message:v.state==="error"?"Archive update incomplete":last+(v.state==="success"?" · verified":"");
        vaultNote.title=(v.latest?v.latest.fresh+"/"+v.latest.stocks+" fresh stocks · "+v.latest.date+" · ":"")+v.message;
        if(v.state==="success"&&vaultPending&&!reloaded){
          vaultPending=false;
          // Reload only for new completed-session data; retain browser holdings.
          if(v.target&&v.target!==window.STRATEGY_G_PANEL_DATA?.date){reloaded=true;location.reload();}
        }else if(v.state==="error")vaultPending=false;
      }catch(_){vault.disabled=false;vault.textContent="Update Data Vault";vaultNote.textContent="Archive service unavailable";vaultNote.dataset.tone="error";}
      finally{vaultBusy=false;}
    }
    vault.onclick=()=>vaultPoll(true);
    if(LOCAL&&window.trinityLedger?.enabled){
      vaultNote.textContent="Scheduled close refresh · "+(window.DASHBOARD_UPDATE_STATUS?.vault||"Awaiting status");
      box.append(vaultNote);
    }else if(LOCAL){box.append(vault,vaultNote);vaultPoll();setInterval(()=>vaultPoll(),3000);}
    box.append(status,refresh,pause,soundButton,exp,imp,file);bar.append(box);
    document.addEventListener("sectorrs:strategy-g-rendered",()=>{render();tick();});
    document.addEventListener("visibilitychange",()=>{if(!document.hidden)tick();});
    setInterval(tick,60000);setInterval(render,10000);render();tick();
  }
  document.addEventListener("DOMContentLoaded",mount);
})();
