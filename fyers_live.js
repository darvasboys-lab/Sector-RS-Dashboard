/* FYERS live display only. No changes to Yahoo data or Strategy G decisions. */
(()=>{
  const LOCAL=location.origin==="http://127.0.0.1:8765";
  const FOCUS=document.body?.dataset.strategyGFocus==="true";
  const keys=["SectorRS.strategyG.v1","SectorRS.myWatchlist.v1","SectorRS.watchTracking.v1","SectorRS.fixedWatchlistMin.v1","SectorRS.watchlistCollapsed.v1","SectorRS.boxOrder.v1","SectorRS.threeGemsLayout.v1","SectorRS.topBarLayout.v1"];
  let session=null,quotes={},busy=false,enabled=true;
  const requested=new Set();
  const indexNames=[["INDEX:NIFTY50","NIFTY 50"],["INDEX:SMALLCAP100","SMALLCAP 100"]];
  let indexQuotes={},indexOpen=null,indexConnected=false,indexUpdated=null,indexChanged=null,indexCount=0,indexHost=null;
  let requestTick=()=>{};
  const cardQuote=s=>{const q=quotes[s];const age=q?(Date.now()-Date.parse(q.receivedAt))/1000:Infinity;return q&&age>=-5&&age<=(indexOpen===false?360:45)?q:null};
  const quote=s=>indexOpen===true?cardQuote(s):null;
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
  // Only surface known local bridge messages. Never display credentials,
  // authorization URLs or arbitrary upstream response bodies.
  const safeMessage=s=>typeof s==="string"&&/^(Local (authorization required|access only|service error; (retry from dashboard\.|no credentials logged\.))|FYERS (session (expired|rejected)\. Reauthorize\.|network unavailable\.|rate limit\. Paused for 5 minutes\.|rate-limit cooldown; cached prices only\.|quote service unavailable\.|quote response unavailable\.|returned invalid quote data\.|returned no TCS quote\.|authorization network failure\.|authorization response unavailable\.|rejected authorization\. Check your app and redirect URL\.)|Authorize FYERS first\.|No saved FYERS app on this Windows user\..*|Enter your existing non-trading App ID ending -100 and App Secret\.|Paste the complete FYERS redirect URL from this login\.|Use the registered FYERS-hosted redirect URL from the current login\.|Invalid FYERS return\. Start login again\.|Expired or already-used FYERS login\.|Token received but read-only quote verification failed\.|Invalid FYERS authorization response\.)$/.test(s)?s:null;
  async function localJSON(path,options={}){
    let r;try{r=await fetch(path,{...options,cache:"no-store"});}catch(_){throw Error("Local bridge unreachable · restart Open FYERS SectorRS.cmd");}
    let b;try{b=await r.json();}catch(_){throw Error("Local bridge returned non-JSON · restart correct server");}
    if(!r.ok){const e=Error(safeMessage(b?.error)||"Local bridge HTTP "+r.status);e.httpStatus=r.status;throw e;}
    if(!b||typeof b!=="object")throw Error("Invalid local bridge response");
    return b;
  }
  async function getStatus(){
    const b=await localJSON("/api/fyers/status");
    if(typeof b.connected!=="boolean"||typeof b.csrf!=="string"||!b.csrf)throw Error("Invalid local bridge status · restart correct server");
    return b;
  }
  async function post(path,data){
    const send=()=>localJSON(path,{method:"POST",headers:{"Content-Type":"application/json","X-SectorRS-CSRF":session.csrf},body:JSON.stringify(data)});
    try{return await send();}catch(e){
      // A server restart can invalidate the browser's cached CSRF.
      // Retry only read-only quotes, never login/authorization actions.
      if(path!=="/api/fyers/quotes"||e.httpStatus!==403)throw e;
      session=await getStatus();
      if(!session.connected)throw Error("FYERS session unavailable · Connect FYERS");
      return await send();
    }
  }
  function topSymbols(){return [...new Set([...document.querySelectorAll("#strategyGPanel .sg-link")].map(n=>n.textContent.trim()).filter(symbol))].slice(0,3);}
  function automaticSymbols(){
    const set=new Set(),add=s=>{if(symbol(s))set.add(s)};
    topSymbols().forEach(add);
    if(FOCUS)return [...set];
    const watch=[...document.querySelectorAll("#fwRows .fw-row")].slice(0,20);
    watch.forEach(n=>add(n.firstElementChild?.textContent.trim()));
    return [...set];
  }
  function requestOne(s){
    if(!LOCAL||!enabled||!symbol(s))return;
    requested.add(s);requestTick();
  }
  function decorateManual(){
    if(!LOCAL||FOCUS)return;
    const auto=new Set(automaticSymbols());
    // Existing scanner and sector rows already have an explicit symbol
    // on their Add Watchlist control. Never infer it from arbitrary text.
    document.querySelectorAll("[data-add-watch]").forEach(n=>{
      const s=n.dataset.addWatch,host=n.closest("td");
      if(!host||!symbol(s))return;
      let btn=host.querySelector(".fy-load-one");
      if(auto.has(s)){btn?.remove();return;}
      if(!btn){btn=el("button","Load live","fy-load-one");btn.type="button";n.after(btn);}
      btn.dataset.fySymbol=s;
      btn.disabled=!enabled||requested.has(s);
      btn.textContent=requested.has(s)?"Loading…":quote(s)?"Refresh live":"Load live";
      btn.title="Fetch one FYERS quote on demand; no automatic polling";
      btn.onclick=e=>{e.preventDefault();e.stopPropagation();requestOne(s);btn.textContent="Loading…";btn.disabled=true;};
      updateLabel(host,s);
    });
    // The editable watchlist table can include symbols beyond the
    // 20 automatic watchlist slots. They get the same manual control.
    document.querySelectorAll("#mwBody tr").forEach(row=>{
      const host=row.cells[1],s=(host?.querySelector("strong")?.textContent||host?.firstChild?.textContent||"").trim();
      if(!host||!symbol(s))return;
      let btn=host.querySelector(".fy-load-one");
      if(auto.has(s)){btn?.remove();return;}
      if(!btn){btn=el("button","Load live","fy-load-one");btn.type="button";host.append(btn);}
      btn.disabled=!enabled||requested.has(s);
      btn.textContent=requested.has(s)?"Loading…":quote(s)?"Refresh live":"Load live";
      btn.onclick=e=>{e.preventDefault();e.stopPropagation();requestOne(s);btn.textContent="Loading…";btn.disabled=true;};
    });
  }
  function updateLabel(host,s,card=false){
    if(!host)return;
    let n=host.querySelector(":scope > .fy-live-label");
    const q=card?cardQuote(s):quote(s);
    if(!q){
      if(card&&FOCUS){
        if(!n){n=el("div",undefined,"fy-live-label fy-card-quote");host.append(n);}
        n.replaceChildren(el("span","FYERS CMP —"),el("small",!LOCAL?"Local bridge required":!enabled?"Paused":"Quote unavailable","fy-received"));
        n.title="Verified daily close above is unchanged. No fresh FYERS quote available.";
      }else n?.remove();
      return;
    }
    if(!n){n=el("div",undefined,"fy-live-label");host.append(n);}
    const label="FYERS CMP";
    n.replaceChildren(el("span",label+" "+money(q.price)),el("strong",pct(q.changePct),q.changePct>0?"fy-up":q.changePct<0?"fy-down":""));
    if(card&&FOCUS)n.append(el("small",new Date(q.receivedAt).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour12:false})+" IST · "+(indexOpen===false?"Market closed":"Received"),"fy-received"));
    n.title="Read-only FYERS quote received "+new Date(q.receivedAt).toLocaleTimeString("en-IN",{timeZone:"Asia/Kolkata"})+" IST; "+(indexOpen===false?"market closed; last available quote":"not a confirmed daily close")+". Percentage versus broker previous close.";
    if(card)n.classList.add("fy-card-quote");
  }
  function renderNifty(){
    const host=document.getElementById("tmNifty");if(!host)return;
    const p=document.getElementById("tmNiftyPrice"),v=document.getElementById("tmNiftyChange"),mode=document.getElementById("tmNiftyMode"),stamp=document.getElementById("tmNiftyDate");
    const q=indexQuotes["INDEX:NIFTY50"],age=q?(Date.now()-Date.parse(q.receivedAt))/1000:Infinity;
    const live=enabled&&indexConnected&&q&&Number.isFinite(q.price)&&q.price>0&&age>=-5&&age<=(indexOpen===false?360:45);
    const saved=typeof trinityMarketHeader!=="undefined"?trinityMarketHeader.savedNifty(window.MARKET_INDEX_DATA):null;
    const shown=live?q:saved;
    p.textContent=shown?shown.price.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2}):"—";
    v.textContent=pct(shown?.changePct);
    v.dataset.tone=Number.isFinite(shown?.changePct)?shown.changePct>0?"up":shown.changePct<0?"down":"flat":"flat";
    mode.textContent=live?"CMP":saved?"CLOSE":"CMP";
    stamp.textContent=live?(indexOpen===false?"Market closed · ":"FYERS · ")+new Date(q.receivedAt).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour12:false})+" IST":saved?"Saved NSE close · "+saved.date:"Quote unavailable";
    host.title=live?"FYERS quote received "+q.receivedAt+"; % change versus previous close, not exchange tick timestamp.":saved?"Historical official NSE index close, not live CMP.":"No usable Nifty quote.";
  }
  function renderTicker(){
    renderNifty();
    if(!indexHost)return;
    indexHost.replaceChildren();
    for(const [key,label] of indexNames){
      const q=indexQuotes[key],age=q?(Date.now()-Date.parse(q.receivedAt))/1000:Infinity;
      const valid=!!q&&age>=-5&&age<=(indexOpen?45:360);
      const cell=el("span",undefined,"fy-index");
      cell.append(el("span",label,"fy-index-name"));
      cell.append(el("strong",valid?q.price.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2}):"—"));
      if(valid){
        cell.append(el("span",pct(q.changePct),q.changePct>0?"fy-up":q.changePct<0?"fy-down":""));
        cell.title="FYERS quote received "+q.receivedAt+"; not an exchange tick timestamp.";
      }
      indexHost.append(cell);
    }
    const gift=el("span",undefined,"fy-index");gift.append(el("span","GIFT NIFTY","fy-index-name"),el("span","—"));
    gift.title="No confirmed GIFT Nifty instrument in this FYERS integration.";indexHost.append(gift);
    const age=indexUpdated?(Date.now()-Date.parse(indexUpdated))/1000:Infinity;
    const fresh=indexConnected&&indexOpen===true&&age>=-5&&age<=45&&enabled;
    const status=el("span",!LOCAL?"Offline dashboard":!enabled?"Paused":!indexConnected?"FYERS not verified":indexOpen===false?"Market closed":fresh?"● Receiving FYERS quotes":"● No recent index quote","fy-index-health");
    status.style.color=fresh?"#86efac":"#a1afbf";indexHost.append(status);
    const fmt=t=>new Date(t).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour12:false});
    if(indexUpdated)indexHost.append(el("span","Received "+fmt(indexUpdated)+" IST · #"+indexCount,"fy-index-time"));
    if(indexChanged)indexHost.append(el("span","Price changed "+fmt(indexChanged)+" IST","fy-index-time"));
  }
  function acceptIndices(result){
    const next=Object.fromEntries(indexNames.filter(([k])=>result.quotes?.[k]).map(([k])=>[k,result.quotes[k]]));
    const stamp=Object.values(next).map(q=>q.receivedAt).sort().at(-1);
    if(stamp&&stamp!==indexUpdated){
      indexCount++;
      if(indexNames.some(([k])=>next[k]&&indexQuotes[k]&&next[k].price!==indexQuotes[k].price))indexChanged=stamp;
      indexUpdated=stamp;
    }
    indexQuotes=next;indexOpen=result.marketOpen;indexConnected=result.connected===true;renderTicker();
  }
  function draw(){
    document.querySelectorAll("#strategyGPanel .sg-card").forEach(n=>updateLabel(n.querySelector(".sg-price"),n.querySelector(".sg-link")?.textContent.trim(),true));
    if(!FOCUS)document.querySelectorAll("#stockBody tr, #mwBody tr").forEach(n=>{const cell=n.cells[1];if(cell)updateLabel(cell,(cell.querySelector("strong")?.textContent||cell.firstChild?.textContent||"").trim())});
    document.dispatchEvent(new Event("sectorrs:fyers-quotes"));
    decorateManual();
  }
  function mount(){
    const bar=document.querySelector(".top-bar");if(!bar)return;
    const style=el("style");
    style.textContent="#fyToolbar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:6px 0 12px;padding:8px 12px;border:1px solid #526b8538;border-radius:10px;background:#1b2b3b88;font:12px system-ui;color:#c6d8eb}#fyToolbar button{font-size:11px;padding:5px 8px}.fy-live-label{font-size:11px;font-weight:650;color:#92caff;display:flex;flex-wrap:wrap;gap:4px 8px;grid-column:1/-1}.fy-live-label .fy-up{color:#86efac}.fy-live-label .fy-down{color:#ff9e9e}#fyDialog{background:#182331;color:#e6edf3;border:1px solid #49607d;border-radius:12px;width:min(420px,90vw);padding:16px}#fyDialog input{display:block;width:100%;box-sizing:border-box;margin:8px 0;padding:8px;background:#101720;color:#e6edf3;border:1px solid #526b85;border-radius:6px}#fyDialog::backdrop{background:#0009}";
    style.textContent+="#fyIndexTicker{display:flex;align-items:center;gap:6px 13px;flex-wrap:wrap;border:1px solid #34465b;border-radius:8px;padding:5px 9px;margin:0 0 6px;background:#142030;color:#d9e4f1;font:11px system-ui;font-variant-numeric:tabular-nums}#fyIndexTicker .fy-index{display:inline-flex;gap:5px;align-items:center;white-space:nowrap}#fyIndexTicker .fy-index-name,#fyIndexTicker .fy-index-time{color:#a1afbf;font-size:10px}#fyIndexTicker .fy-up{color:#86efac}#fyIndexTicker .fy-down{color:#ff9e9e}#fyIndexTicker .fy-index-health{font-weight:700;font-size:10px}";
    style.textContent+="#strategyGPanel .fy-card-quote{font-size:12px;align-items:center;justify-content:space-between;gap:4px;font-variant-numeric:tabular-nums}#strategyGPanel .fy-card-quote strong{font-size:15px;font-weight:800}";
    style.textContent+=".fy-load-one{display:inline-block;margin:4px 0 2px;padding:3px 7px;font-size:10px;border:1px solid #526b85;color:#a9d2ff;background:#203247;border-radius:6px}.fy-load-one:disabled{opacity:.5}";
    document.head.append(style);
    const box=el("div");box.id="fyToolbar";
    const status=el("span",LOCAL?"FYERS · checking session":"FYERS · offline dashboard","fy-connection-status");
    status.setAttribute("role","status");
    const connect=el("button",LOCAL?"Connect FYERS":"Open FYERS dashboard ↗");
    const exp=el("button","Export browser settings");
    exp.onclick=()=>{try{download()}catch(_){alert("Browser settings unavailable.")}};
    box.append(status,connect,exp);
    const anchor=document.getElementById("strategyGPanel")||bar;
    if(FOCUS){
      bar.append(box);renderNifty();draw();
      document.addEventListener("sectorrs:strategy-g-rendered",draw);
    }else{
      indexHost=el("div");indexHost.id="fyIndexTicker";indexHost.setAttribute("aria-label","FYERS market quote monitor");
      anchor.before(indexHost,box);renderTicker();
    }
    if(!LOCAL){connect.onclick=()=>window.open("http://127.0.0.1:8765/rs_leadership.html","_blank","noopener");return;}
    const imp=el("button","Import browser settings"),file=el("input");file.type="file";file.accept=".json,application/json";file.hidden=true;imp.onclick=()=>file.click();file.onchange=()=>importSettings(file.files[0]);
    const toggle=el("button","Pause live");toggle.onclick=()=>{enabled=!enabled;toggle.textContent=enabled?"Pause live":"Resume live";if(!enabled){quotes={};requested.clear();indexQuotes={};indexConnected=false;renderTicker();status.textContent="FYERS · paused";status.dataset.tone="muted";draw();}else tick();};
    box.append(imp,file,toggle);
    if(!FOCUS)box.append(el("span","Auto: Top 3 + first 20 watchlist · other stocks: Load live"));
    const dialog=el("dialog");dialog.id="fyDialog";
    const title=el("h3","Unlock FYERS");
    const note=el("p","Use your existing CCS non-trading app. No new app or redirect change needed. A valid Windows CCS session is reused automatically.");
    const redirect=el("code","https://trade.fyers.in/api-login/redirect-uri/index.html");
    const fields=el("div"),app=el("input"),secret=el("input");
    app.placeholder="Existing non-trading App ID (-100)";app.autocomplete="off";
    secret.placeholder="Existing App Secret";secret.type="password";secret.autocomplete="off";
    fields.append(app,secret);
    const login=el("button","Authorize FYERS · open login"),close=el("button","Close"),msg=el("p","");
    const changeApp=el("button","Use different / edit saved app");changeApp.type="button";
    changeApp.onclick=()=>{fields.hidden=!fields.hidden;login.hidden=false;changeApp.textContent=fields.hidden?"Use different / edit saved app":"Hide app fields (blank = saved app)";};
    const test=el("button","Test connection");
    const link=el("a","Open FYERS login again ↗");link.target="_blank";link.rel="noopener noreferrer";link.hidden=true;link.style.display="none";
    const redirectHelp=el("p","After completing FYERS login and 2FA, copy the FULL address from the browser address bar (Ctrl+L, Ctrl+C). Even if the redirect page looks blank, paste the address here only if it includes auth_code and state. If you land on the normal FYERS homepage, check your existing app’s registered redirect URL.");redirectHelp.hidden=true;
    redirectHelp.style.fontSize="12px";
    const returned=el("input");returned.type="password";returned.autocomplete="off";returned.placeholder="Paste full FYERS redirect URL";
    returned.hidden=true;
    const finish=el("button","Connect FYERS");finish.hidden=true;
    close.onclick=()=>{secret.value="";returned.value="";dialog.close();};
    dialog.append(title,note,redirect,fields,changeApp,login,link,redirectHelp,returned,finish,test,close,msg);document.body.append(dialog);
    // The existing CSS declares display:block for inputs, so use inline
    // display on the optional redirect field as well as the hidden flag.
    const showReturn=v=>{returned.hidden=!v;returned.style.display=v?"block":"none";finish.hidden=!v;link.hidden=!v;link.style.display=v?"inline-block":"none";redirectHelp.hidden=!v;};
    connect.onclick=async()=>{
      msg.textContent="Checking saved CCS login…";app.value="";secret.value="";returned.value="";showReturn(false);
      fields.hidden=true;login.disabled=true;test.disabled=true;dialog.showModal();
      try{
        session=await getStatus();
        fields.hidden=!!session.savedApp||!!session.connected;
        login.hidden=false;login.textContent=session.connected?"Reauthorize FYERS · open login":"Authorize FYERS · open login";
        test.disabled=!session.connected;
        msg.textContent=session.connected?"Existing FYERS session found. Test connection first, or reauthorize if needed.":session.savedApp?"Saved CCS app found. Authorize using your existing FYERS login.":"No saved app found on this Windows account. Enter the existing app credentials locally once.";
      }catch(e){msg.textContent=e.message;}
      finally{login.disabled=false;}
    };
    login.onclick=async()=>{
      // Open synchronously from the user's click, before any fetch; Chrome
      // may otherwise suppress the login tab. Detach the opener immediately.
      let tab=null;
      try{tab=window.open("about:blank","_blank");if(tab){tab.opener=null;tab.document.title="Preparing FYERS login";tab.document.body.textContent="Preparing your FYERS login…";}}catch(_){tab=null;}
      login.disabled=true;msg.textContent="Preparing authorization…";showReturn(false);
      try{
        session=await getStatus();
        const result=await post("/api/fyers/authorize",{app:app.value,secret:secret.value});
        const target=new URL(result.url);
        if(target.origin!=="https://api-t1.fyers.in"||target.pathname!=="/api/v3/generate-authcode")throw Error("Unexpected FYERS login address");
        secret.value="";link.href=target.href;showReturn(true);
        let opened=false;try{if(tab&&!tab.closed){tab.location.replace(target.href);opened=true;}}catch(_){}
        msg.textContent=opened?"FYERS login opened in a new tab. Complete 2FA, copy the full redirect address, and return here.":"Login tab blocked or closed. Click Open FYERS login again above.";
      }catch(e){secret.value="";try{if(tab&&!tab.closed)tab.close();}catch(_){}msg.textContent=e.message;}
      finally{login.disabled=false;}
    };
    finish.onclick=async()=>{
      try{const u=new URL(returned.value.trim());if(!u.searchParams.get("auth_code")||!u.searchParams.get("state"))throw Error();}catch(_){msg.textContent="This address is missing auth_code or state. Complete FYERS login and copy the full redirect address, not the home page.";return;}
      finish.disabled=true;msg.textContent="Verifying FYERS market-data access…";
      try{
        await post("/api/fyers/finish",{url:returned.value});
        returned.value="";showReturn(false);
        session=await getStatus();
        fields.hidden=true;login.hidden=false;login.textContent="Reauthorize FYERS · open login";test.disabled=false;
        msg.textContent="FYERS connected · read-only quote verified. Close this window.";
        tick();
      }catch(e){returned.value="";msg.textContent=e.message+" · Start authorization again if needed.";}
      finally{finish.disabled=false;}
    };
    test.onclick=async()=>{
      test.disabled=true;msg.textContent="Testing a single TCS quote…";
      try{
        session=await getStatus();
        const r=await post("/api/fyers/test",{});
        msg.textContent="FYERS verified · TCS "+money(r.quote.price)+(r.marketOpen?" · regular session":" · last available quote (market closed)");
      }catch(e){msg.textContent=e.message;session=null;login.hidden=false;}
      finally{test.disabled=false;}
    };
    async function tick(){
      if(busy||!enabled||document.hidden)return;busy=true;
      const manual=[...requested].slice(0,50);
      manual.forEach(s=>requested.delete(s));
      try{
        if(!session||!session.connected)session=await getStatus();
        if(!enabled)return;
        if(!session.connected){quotes={};indexQuotes={};indexConnected=false;renderTicker();status.textContent="FYERS · Connect / sign in to CCS";status.dataset.tone="muted";connect.textContent="Connect FYERS";draw();return;}
        connect.textContent="FYERS settings";
        const automatic=automaticSymbols();
        const wanted=FOCUS?["INDEX:NIFTY50",...topSymbols()]:[...new Set([...indexNames.map(([k])=>k),...automatic,...manual])].slice(0,100);
        if(!wanted.length){status.textContent="FYERS · saved session · no selected stocks";status.dataset.tone="muted";quotes={};draw();return;}
        const result=await post("/api/fyers/quotes",{symbols:wanted,top3:topSymbols()});
        if(!enabled)return;
        acceptIndices(result);
        const next=Object.fromEntries(Object.entries(result.quotes||{}).filter(([k])=>!k.startsWith("INDEX:")));
        // Expire manual quotes naturally; never re-request them automatically.
        const keep=Object.fromEntries(Object.keys(quotes).filter(s=>!wanted.includes(s)&&cardQuote(s)).map(s=>[s,quotes[s]]));
        quotes=result.connected?{...keep,...next}:{};session.connected=result.connected;
        const count=topSymbols().filter(s=>!!cardQuote(s)).length;
        status.textContent=FOCUS?(result.connected&&(count>0||indexQuotes["INDEX:NIFTY50"])?"FYERS · "+(result.marketOpen?"quotes received":"market closed")+" · "+count+"/"+topSymbols().length:result.connected?"FYERS · "+(safeMessage(result.status)||"no fresh quote"):"FYERS · "+(safeMessage(result.status)||"Connect / sign in to CCS")):(safeMessage(result.status)||"FYERS · unavailable");
        status.title=safeMessage(result.status)||"Read-only quotes";
        status.dataset.tone=result.connected&&count>0?"ok":"muted";
        draw();
      }catch(e){quotes={};session=null;indexQuotes={};indexConnected=false;renderTicker();status.textContent="FYERS · "+(e instanceof Error&&/^(Local bridge|Local authorization|Local service|Local access|Invalid local bridge|FYERS session unavailable)/.test(e.message)?e.message:"Display / connection error · restart bridge");status.title=status.textContent;status.dataset.tone="muted";draw();}
      finally{busy=false;decorateManual();}
    }
    // No calls when hidden; cached quotes expire independently of polling.
    requestTick=tick;
    // Re-render manual controls after the existing scanners rebuild rows;
    // this does not make an API call.
    let scheduled=false;
    const rowObserver=new MutationObserver(records=>{
      if(!records.some(r=>[...r.addedNodes].some(n=>n.nodeName==="TR")||[...r.removedNodes].some(n=>n.nodeName==="TR")))return;
      if(scheduled)return;scheduled=true;setTimeout(()=>{scheduled=false;decorateManual();},50);
    });
    document.querySelectorAll("tbody").forEach(n=>rowObserver.observe(n,{childList:true}));
    decorateManual();
    setInterval(()=>{let changed=false;for(const s of Object.keys(quotes)){if(!cardQuote(s)){delete quotes[s];changed=true;}}if(changed){if(FOCUS){const count=topSymbols().filter(s=>!!cardQuote(s)).length;status.textContent=count?"FYERS · "+count+"/"+topSymbols().length+" quotes available":"FYERS · no fresh quote";status.dataset.tone=count?"ok":"muted";}draw();}},5000);
    setInterval(renderTicker,5000);
    setInterval(tick,15000);document.addEventListener("visibilitychange",()=>{if(!document.hidden)tick()});
    tick();
  }
  document.addEventListener("DOMContentLoaded",mount);
})();
