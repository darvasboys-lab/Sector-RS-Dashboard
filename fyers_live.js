/* FYERS live display only. No changes to Yahoo data or Strategy G decisions. */
(()=>{
  const LOCAL=location.origin==="http://127.0.0.1:8765";
  const keys=["SectorRS.strategyG.v1","SectorRS.myWatchlist.v1","SectorRS.watchTracking.v1","SectorRS.fixedWatchlistMin.v1","SectorRS.watchlistCollapsed.v1","SectorRS.boxOrder.v1"];
  let session=null,quotes={},busy=false,enabled=true;
  const quote=s=>{const q=quotes[s];const age=q?(Date.now()-Date.parse(q.receivedAt))/1000:Infinity;return q&&age>=-5&&age<=45?q:null};
  window.sectorFyers={quote};
  const el=(tag,txt,cls)=>{const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n};
  const money=v=>"₹"+v.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2});
  const pct=v=>Number.isFinite(v)?(v>0?"+":"")+v.toFixed(2)+"%":"—";
  const symbol=v=>typeof v==="string"&&/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(v);
  function download(){
    const values={};for(const k of keys){const v=localStorage.getItem(k);if(v!==null)values[k]=v;}
    const a=el("a");const url=URL.createObjectURL(new Blob([JSON.stringify({version:1,values},null,2)],{type:"application/json"}));
    a.href=url;a.download="SectorRS-browser-settings.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
  }
  async function importSettings(file){
    if(!file||file.size>1000000)return;
    try{
      const d=JSON.parse(await file.text());if(d.version!==1||!d.values||typeof d.values!=="object")throw Error();
      if(!confirm("Import selected dashboard settings into this browser address? Existing settings at this address will be replaced."))return;
      for(const k of keys){const v=d.values[k];if(typeof v==="string")localStorage.setItem(k,v);}
      location.reload();
    }catch(_){alert("Unable to import dashboard settings.");}
  }
  async function post(path,data){
    const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json","X-SectorRS-CSRF":session.csrf},body:JSON.stringify(data),cache:"no-store"});
    const b=await r.json();if(!r.ok)throw Error(b.error||"FYERS unavailable");return b;
  }
  function visibleSymbols(){
    const set=new Set(),add=s=>{if(symbol(s))set.add(s)};
    document.querySelectorAll("#strategyGPanel .sg-link").forEach(n=>add(n.textContent.trim()));
    document.querySelectorAll("#fwRows .fw-row").forEach(n=>add(n.firstElementChild?.textContent.trim()));
    document.querySelectorAll("#stockBody tr, #mwBody tr").forEach(n=>{if(n.getClientRects().length)add((n.cells[1]?.querySelector("strong")?.textContent||n.cells[1]?.firstChild?.textContent||"").trim())});
    return [...set].slice(0,100);
  }
  function updateLabel(host,s){
    if(!host)return;
    let n=host.querySelector(":scope > .fy-live-label");
    const q=quote(s);
    if(!q){n?.remove();return;}
    if(!n){n=el("div",undefined,"fy-live-label");host.append(n);}
    n.replaceChildren(el("span","FYERS "+money(q.price)),el("strong",pct(q.changePct),q.changePct>0?"fy-up":q.changePct<0?"fy-down":""));
    n.title="Read-only FYERS quote received "+new Date(q.receivedAt).toLocaleTimeString("en-IN",{timeZone:"Asia/Kolkata"})+" IST; not a confirmed daily close.";
  }
  function draw(){
    document.querySelectorAll("#strategyGPanel .sg-card").forEach(n=>updateLabel(n.querySelector(".sg-price"),n.querySelector(".sg-link")?.textContent.trim()));
    document.querySelectorAll("#stockBody tr, #mwBody tr").forEach(n=>{const cell=n.cells[1];if(cell)updateLabel(cell,(cell.querySelector("strong")?.textContent||cell.firstChild?.textContent||"").trim())});
    document.dispatchEvent(new Event("sectorrs:fyers-quotes"));
  }
  function mount(){
    const bar=document.querySelector(".top-bar");if(!bar)return;
    const style=el("style");
    style.textContent="#fyToolbar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:6px 0 12px;padding:8px 12px;border:1px solid #526b8538;border-radius:10px;background:#1b2b3b88;font:12px system-ui;color:#c6d8eb}#fyToolbar button{font-size:11px;padding:5px 8px}.fy-live-label{font-size:11px;font-weight:650;color:#92caff;display:flex;flex-wrap:wrap;gap:4px 8px;grid-column:1/-1}.fy-live-label .fy-up{color:#86efac}.fy-live-label .fy-down{color:#ff9e9e}#fyDialog{background:#182331;color:#e6edf3;border:1px solid #49607d;border-radius:12px;width:min(420px,90vw);padding:16px}#fyDialog input{display:block;width:100%;box-sizing:border-box;margin:8px 0;padding:8px;background:#101720;color:#e6edf3;border:1px solid #526b85;border-radius:6px}#fyDialog::backdrop{background:#0009}";
    document.head.append(style);
    const box=el("div");box.id="fyToolbar";
    const status=el("span",LOCAL?"FYERS · checking session":"FYERS · open local live dashboard");
    const connect=el("button",LOCAL?"Connect FYERS":"Open FYERS dashboard ↗");
    const exp=el("button","Export browser settings");
    exp.onclick=()=>{try{download()}catch(_){alert("Browser settings unavailable.")}};
    box.append(status,connect,exp);
    const anchor=document.getElementById("strategyGPanel")||bar;
    anchor.before(box);
    if(!LOCAL){connect.onclick=()=>window.open("http://127.0.0.1:8765/rs_leadership.html","_blank","noopener");return;}
    const imp=el("button","Import browser settings"),file=el("input");file.type="file";file.accept=".json,application/json";file.hidden=true;imp.onclick=()=>file.click();file.onchange=()=>importSettings(file.files[0]);
    const toggle=el("button","Pause live");toggle.onclick=()=>{enabled=!enabled;toggle.textContent=enabled?"Pause live":"Resume live";if(!enabled){quotes={};status.textContent="FYERS · paused";draw();}else tick();};
    box.append(imp,file,toggle);
    const dialog=el("dialog");dialog.id="fyDialog";
    const title=el("h3","Unlock FYERS");
    const note=el("p","If CCS is already signed in on this Windows account, its valid session is reused automatically. Otherwise sign in to CCS, or create a separate non-trading app with the redirect URL below. Do not change your CCS app redirect.");
    const redirect=el("code","http://127.0.0.1:8765/fyers/callback");
    const app=el("input");app.placeholder="Non-trading App ID (-100)";app.autocomplete="off";
    const secret=el("input");secret.placeholder="App Secret";secret.type="password";secret.autocomplete="off";
    const login=el("button","Authorize FYERS"),close=el("button","Close"),msg=el("p","");
    close.onclick=()=>dialog.close();
    dialog.append(title,note,redirect,app,secret,login,close,msg);document.body.append(dialog);
    connect.onclick=()=>{msg.textContent="";app.value="";secret.value="";dialog.showModal();};
    login.onclick=async()=>{
      login.disabled=true;msg.textContent="Preparing authorization…";
      try{
        session=await (await fetch("/api/fyers/status",{cache:"no-store"})).json();
        const result=await post("/api/fyers/authorize",{app:app.value,secret:secret.value});
        secret.value="";location.assign(result.url);
      }catch(e){secret.value="";msg.textContent=e.message;}
      finally{login.disabled=false;}
    };
    async function tick(){
      if(busy||!enabled||document.hidden)return;busy=true;
      try{
        if(!session||!session.connected)session=await (await fetch("/api/fyers/status",{cache:"no-store"})).json();
        if(!enabled)return;
        if(!session.connected){quotes={};status.textContent="FYERS · Connect / sign in to CCS";connect.textContent="Connect FYERS";draw();return;}
        connect.textContent="FYERS settings";
        const result=await post("/api/fyers/quotes",{symbols:visibleSymbols()});
        if(!enabled)return;
        quotes=result.quotes||{};session.connected=result.connected;
        status.textContent=result.status||"FYERS · unavailable";draw();
      }catch(_){quotes={};session=null;status.textContent="FYERS · local connection unavailable";draw();}
      finally{busy=false;}
    }
    // No calls when hidden; cached quotes expire independently of polling.
    setInterval(()=>{if(Object.keys(quotes).some(s=>!quote(s)))draw();},5000);
    setInterval(tick,15000);document.addEventListener("visibilitychange",()=>{if(!document.hidden)tick()});
    tick();
  }
  document.addEventListener("DOMContentLoaded",mount);
})();
