/* Display-only free quote service. No strategy calculations are modified. */
(()=>{
  const LOCAL=location.origin==="http://127.0.0.1:8765";
  const keys=["SectorRS.strategyG.v1","SectorRS.myWatchlist.v1","SectorRS.watchTracking.v1","SectorRS.fixedWatchlistMin.v1","SectorRS.watchlistCollapsed.v1","SectorRS.boxOrder.v1","SectorRS.threeGemsLayout.v1","SectorRS.topBarLayout.v1"];
  const el=(tag,txt,cls)=>{const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n};
  const money=v=>v.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2});
  const pct=v=>Number.isFinite(v)?(v>0?"+":"")+v.toFixed(2)+"%":"—";
  const symbols=()=>[...new Set([...document.querySelectorAll("#strategyGPanel .sg-link")].map(n=>n.textContent.trim()).filter(s=>/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(s)))].slice(0,3);
  let quotes={},opened=false,enabled=true,busy=false,configured=false,status=null,lastError="";
  function quote(s){const q=quotes[s],age=q?(Date.now()-Date.parse(q.quoteAt))/1000:Infinity;return enabled&&q&&Number.isFinite(q.price)&&q.price>0&&age>=-60&&age<=(opened?1200:7*86400)?q:null;}
  const time=q=>new Date(q.quoteAt).toLocaleString("en-GB",{timeZone:"Asia/Kolkata",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",hour12:false})+" IST";
  const source=q=>q.source==="Google Finance"?"Google Finance":"Yahoo Finance";
  function render(){
    const q=quote("INDEX:NIFTY50"),saved=trinityMarketHeader.savedNifty(window.MARKET_INDEX_DATA),shown=q||saved;
    document.getElementById("tmNiftyPrice").textContent=shown?money(shown.price):"—";
    const c=document.getElementById("tmNiftyChange");c.textContent=pct(shown?.changePct);c.dataset.tone=shown?.changePct>0?"up":shown?.changePct<0?"down":"flat";
    document.getElementById("tmNiftyMode").textContent=q?"CMP":saved?"CLOSE":"CMP";
    document.getElementById("tmNiftyDate").textContent=q?source(q)+" · "+time(q):saved?"Saved NSE close · "+saved.date:"Quote unavailable";
    document.querySelectorAll("#strategyGPanel .sg-card").forEach(card=>{
      const s=card.querySelector(".sg-link")?.textContent.trim(),host=card.querySelector(".sg-price");if(!s||!host)return;
      let n=host.querySelector(".fy-card-quote");if(!n){n=el("div",undefined,"fy-card-quote");host.append(n);}
      const q=quote(s);
      n.replaceChildren(el("span",q?"CMP ₹"+money(q.price):"CMP —"),el("strong",pct(q?.changePct),q?.changePct>0?"fy-up":q?.changePct<0?"fy-down":""),el("small",q?source(q)+" · "+time(q):!enabled?"Paused":!LOCAL?"Open local free quote dashboard":"Quote unavailable · daily close above","fy-received"));
      n.title="Indicative latest available quote only; daily close and EMA20 are unchanged.";
    });
    if(status){const n=symbols().filter(s=>quote(s)).length+(q?1:0);status.textContent=!LOCAL?"Free quotes · local server required":!enabled?"Free quotes · paused":lastError?lastError:"Free quotes · "+n+"/"+(symbols().length+1)+" · "+(configured?"Google → Yahoo":"Yahoo auto · Google optional");status.dataset.tone=n&&!lastError?"ok":"muted";}
  }
  async function tick(){
    if(!LOCAL||!enabled||busy||document.hidden)return;
    busy=true;
    try{
      const requested=["INDEX:NIFTY50",...symbols()];
      const r=await fetch("/api/free-quotes?"+new URLSearchParams({symbols:requested.join(",")}),{cache:"no-store"});
      if(!r.ok)throw Error();
      const b=await r.json();
      if(!enabled)return;
      quotes=b.quotes||{};opened=b.marketOpen===true;configured=b.googleConfigured===true;lastError="";
    }catch(_){lastError="Free quotes · restart Open Free SectorRS.cmd";}
    finally{busy=false;render();}
  }
  function mount(){
    const bar=document.querySelector(".top-bar");if(!bar)return;
    const box=el("div");box.id="fyToolbar"; // preserve existing saved top-bar slot
    status=el("span","Free quotes · checking","fy-connection-status");
    const refresh=el("button","Refresh quotes"),pause=el("button","Pause quotes"),exp=el("button","Export browser settings"),imp=el("button","Import browser settings"),file=el("input");file.type="file";file.hidden=true;file.accept=".json,application/json";
    refresh.onclick=()=>tick();
    pause.onclick=()=>{enabled=!enabled;pause.textContent=enabled?"Pause quotes":"Resume quotes";if(enabled)tick();else render();};
    exp.onclick=()=>{try{const values={};for(const k of keys){const v=localStorage.getItem(k);if(v!==null)values[k]=v;}const a=el("a");const url=URL.createObjectURL(new Blob([JSON.stringify({version:1,values},null,2)],{type:"application/json"}));a.href=url;a.download="SectorRS-browser-settings.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);}catch(_){alert("Browser settings unavailable.");}};
    imp.onclick=()=>file.click();file.onchange=async()=>{try{const f=file.files[0];if(!f||f.size>1000000)return;const d=JSON.parse(await f.text());if(d.version!==1||!d.values)throw Error();if(!confirm("Replace selected browser settings?"))return;for(const k of keys)if(typeof d.values[k]==="string")localStorage.setItem(k,d.values[k]);location.reload();}catch(_){alert("Invalid browser settings file.");}};
    box.append(status,refresh,pause,exp,imp,file);bar.append(box);
    document.addEventListener("sectorrs:strategy-g-rendered",()=>{render();tick();});
    document.addEventListener("visibilitychange",()=>{if(!document.hidden)tick();});
    setInterval(tick,60000);setInterval(render,10000);render();tick();
  }
  document.addEventListener("DOMContentLoaded",mount);
})();
