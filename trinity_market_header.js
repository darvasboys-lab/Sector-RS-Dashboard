/* Display-only 3-session sector leadership change and Nifty fallback. */
const trinityMarketHeader=(()=>{
  const iso=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s);
  const good=x=>Number.isFinite(x)&&x>0;
  function emerging(data,date,allowed=()=>true){
    const dates=[...new Set((data?.daily_dates||[]).map(d=>d[0]).filter(d=>iso(d)&&d<=date))].sort();
    if(dates.length<4)return null;
    const end=dates.at(-1),start=dates.at(-4),now=data.snapshots?.[end],before=data.snapshots?.[start];
    if(!Array.isArray(now)||!Array.isArray(before))return null;
    const old=new Map(before.map(s=>[s[0],s])),rows=[];
    const members=s=>new Map((s?.[6]||[]).filter(r=>allowed(r[0])&&Number.isFinite(r[1])&&r[1]>=0&&r[1]<=100&&good(r[9])).map(r=>[r[0],r[1]]));
    for(const sec of now){
      const prev=old.get(sec[0]);if(!prev)continue;
      const a=members(sec),b=members(prev),same=[...a.keys()].filter(k=>b.has(k));
      if(same.length<3||same.length<.6*Math.max(a.size,b.size))continue;
      const current=same.reduce((n,k)=>n+a.get(k),0)/same.length,prior=same.reduce((n,k)=>n+b.get(k),0)/same.length;
      const change=Math.round((current-prior)*100)/100;
      if(change>0)rows.push({name:sec[0],current,prior,change,count:same.length});
    }
    rows.sort((a,b)=>b.change-a.change||b.current-a.current||a.name.localeCompare(b.name));
    return {start,end,rows:rows.slice(0,3)};
  }
  function savedNifty(raw){
    const rows=(raw?.indices?.nifty50?.rows||[]).filter(r=>iso(r[0])&&good(r[4])).slice().sort((a,b)=>a[0].localeCompare(b[0]));
    const last=rows.at(-1),prev=rows.at(-2);
    return last?{price:last[4],changePct:prev?(last[4]/prev[4]-1)*100:null,date:last[0]}:null;
  }
  function displayEmerging(data,date,allowed,onSector){
    const box=document.getElementById("tmEmergingRows"),stamp=document.getElementById("tmEmergingDate");if(!box||!stamp)return;
    box.replaceChildren();
    const result=emerging(data,date,allowed);
    stamp.textContent=result?result.start.slice(5)+" → "+result.end.slice(5)+" · RS points":"Insufficient daily history";
    if(!result||!result.rows.length){const n=document.createElement("span");n.textContent=result?"No qualifying RS risers":"—";n.className="tm-header-muted";box.append(n);return;}
    for(const r of result.rows){
      const btn=document.createElement("button");btn.type="button";btn.className="tm-emerging-chip";
      const name=document.createElement("span"),v=document.createElement("strong");name.textContent=r.name;v.textContent="+"+r.change.toFixed(1);
      btn.append(name,v);btn.title=r.name+": mean RS "+r.prior.toFixed(2)+" → "+r.current.toFixed(2)+"; "+r.count+" matching eligible stocks, "+result.start+" to "+result.end+". Click sector peers.";
      btn.onclick=()=>onSector(r.name);box.append(btn);
    }
  }
  function indexChart(mid,gift,android){
    const symbol=mid?"NSE:NIFTYMIDSML400":gift?"NSEIX:NIFTY1!":"NSE:NIFTY";
    return chartUrl(symbol,android);
  }
  function chartUrl(symbol,android){
    const path="www.tradingview.com/chart/?symbol="+encodeURIComponent(symbol);
    const web="https://"+path;
    return android?"intent://"+path+"#Intent;scheme=https;package=com.tradingview.tradingviewapp;S.browser_fallback_url="+encodeURIComponent(web)+";end":web;
  }
  function bindCharts(doc,android,open){
    for(const id of ["tmNifty","tmCompactNifty","tmCompactMid"]){
      const card=doc.getElementById(id);
      if(!card||card.dataset.chartLink)continue;
      card.dataset.chartLink="true";
      card.setAttribute("role","link");
      card.tabIndex=0;
      card.style.cursor="pointer";
      function activate(event){
        if(event.defaultPrevented||card.closest(".tm-top-editing"))return;
        const mid=id==="tmCompactMid";
        const label=card.querySelector(id==="tmNifty"?".tm-header-label":".tm-index-label");
        const gift=label?.textContent.trim().startsWith("GIFT NIFTY");
        if(!mid&&!gift&&!label?.textContent.trim().startsWith("NIFTY 50"))return;
        event.preventDefault();
        open(indexChart(mid,gift,android));
      }
      card.addEventListener("click",activate);
      card.addEventListener("keydown",event=>{if(event.key==="Enter"&&!event.repeat)activate(event)});
    }
  }
  function watchSymbols(values){
    return [...new Set((Array.isArray(values)?values:[]).filter(s=>typeof s==="string"&&/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(s)))];
  }
  function watchSwipe(dx,dy){return dx>=52&&dx>Math.abs(dy)*1.7}
  function watchPrice(q,now){
    const age=now-Date.parse(q?.quoteAt);
    return good(q?.price)&&age>=-5000&&age<=(q.open?180000:604800000)?q:null;
  }
  function watchOrder(items,quotes,direction,now){
    if(!direction)return items.slice();
    const changes=new Map(items.map(s=>[s,watchPrice(quotes.get(s),now)?.changePct]));
    return items.slice().sort((a,b)=>{
      const x=changes.get(a),y=changes.get(b);
      if(!Number.isFinite(x))return Number.isFinite(y)?1:0;
      if(!Number.isFinite(y))return -1;
      return direction*(x-y);
    });
  }
  function mountWatch(android,openChart){
    if(document.getElementById("twList")||!window.trinityLedger?.enabled)return;
    const make=(tag,cls,text)=>{
      const n=document.createElement(tag);n.className=cls;
      if(text!=null)n.textContent=text;
      if(tag==="button")n.type="button";
      return n;
    };
    const css=make("style","",`
#twTab{display:none;position:fixed;left:0;top:42%;z-index:850;border:1px solid #fff;border-left:none;background:#175847;color:white;width:29px;height:50px;padding:0;border-radius:0 14px 14px 0;box-shadow:0 3px 14px #143c3422;touch-action:pan-y}
body[data-tm-page=home]:not(:has(dialog[open],.tm-top-editing,.sg-edit-layout)) #twTab{display:grid;place-items:center}
#twList{position:fixed;inset:0 auto 0 0;margin:0;border:none;padding:0;width:min(91vw,410px);max-width:none;height:100dvh;max-height:none;background:linear-gradient(145deg,#ecf7f2,#fffaf0 48%,#f5f8f9);color:#18362f;border-radius:0 25px 25px 0;box-shadow:12px 0 42px #0c332933;font:15px system-ui,sans-serif;overflow:hidden;overscroll-behavior:contain}
#twList[open]{display:flex;flex-direction:column}
#twList::backdrop{background:#09221d66;backdrop-filter:blur(3px)}
body:has(#twList[open]){overflow:hidden}
#twList *{box-sizing:border-box}
#twList [hidden]{display:none!important}
#twList button{font:inherit;color:inherit;cursor:pointer;background:none;border:0;padding:0;min-height:44px;box-shadow:none}
#twList .twHead,#twList .twFoot{padding:16px 18px;display:flex;align-items:center;gap:10px}
#twList .twHead{padding-top:calc(16px + env(safe-area-inset-top))}
#twList .twFoot{padding-bottom:calc(16px + env(safe-area-inset-bottom))}
#twList .twHeading{flex:1;font-size:23px;font-weight:750;letter-spacing:-.7px}
#twList .twEdit{font-size:14px;font-weight:600;color:#226453}
#twList .twClose{font-size:25px;width:40px}
#twList .twSortBar{display:flex;align-items:center;justify-content:space-between;gap:4px;padding:0 16px 8px;margin-top:-8px;flex-wrap:wrap}
#twList .twSortBar button{font-size:13px;font-weight:650;color:#526b61;padding:0 6px;border-radius:13px}
#twList .twSortBar button[aria-pressed="true"]{background:#d9eee5;color:#115941}
#twList .twProgress{font-size:11px;color:#506860;font-variant-numeric:tabular-nums}
#twList .twScroll{overflow-anchor:none;flex:1;overflow:auto;overscroll-behavior:contain;background:#ffffffbd;border-radius:18px;padding:0 14px;margin:0 12px}
#twList .twRow{display:flex;align-items:center;border-bottom:1px solid #153c3014;gap:6px}
#twList .twStock{flex:1;display:flex;align-items:center;justify-content:space-between;text-align:left;gap:8px;padding:14px 0;min-width:0;font-weight:700;font-size:16px}
#twList .twName{overflow-wrap:anywhere;min-width:0}
#twList .twPrice{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
#twList small{display:block;font:12px system-ui;color:#647670;margin-top:4px}
#twList .twUp{color:#087451}#twList .twDown,#twList .twRemove{color:#a8384c}
#twList .twAdd{width:100%;background:#165a49;color:white;border-radius:15px;font-weight:700;min-height:50px}
#twList .twSearch{padding:12px;border:1px solid #becfc7;border-radius:12px;background:white;color:#173c32;margin:0 14px 12px;font:16px system-ui}
#twList .twNote{text-align:center;font-size:14px;line-height:1.6;padding:32px 8px;color:#506860}
#twList .twError{padding:0 16px;color:#a8384c}
@media(prefers-reduced-motion:no-preference){#twList[open]{animation:twSlide .2s ease-out}@keyframes twSlide{from{transform:translateX(-100%)}}}
`);
    const tab=make("button",""),panel=make("dialog",""),head=make("div","twHead"),title=make("div","twHeading"),edit=make("button","twEdit","Edit"),close=make("button","twClose","×");
    tab.id="twTab";tab.title="Open watchlist";tab.setAttribute("aria-label",tab.title);
    tab.innerHTML='<svg width="16" height="20" viewBox="0 0 16 20" aria-hidden="true"><path d="M2 2h12v16l-6-4-6 4Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>';
    panel.id="twList";panel.setAttribute("aria-label","Watchlist");close.setAttribute("aria-label","Close watchlist");
    const input=make("input","twSearch"),list=make("div","twScroll"),foot=make("div","twFoot"),add=make("button","twAdd"),error=make("div","twError");
    input.type="search";input.placeholder="Search NSE symbol";input.setAttribute("aria-label",input.placeholder);error.setAttribute("role","status");
    let direction=0;
    const bar=make("div","twSortBar"),original=make("button","","Added order"),sort=make("button","","% Change ↕"),progress=make("span","twProgress");
    bar.append(original,progress,sort);
    head.append(title,edit,close);foot.append(add);panel.append(head,input,error,bar,list,foot);
    document.head.append(css);document.body.append(tab,panel);
    let key,items=[],universe=[],mode,enabled=true,timer,request,gesture;
    const quotes=new Map(),attempts=new Map(),rows=new Map(),saved=new Map();
    const money=n=>"₹"+n.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2});
    const date=new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Kolkata",day:"numeric",month:"short",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
    function paint(s){
      const el=rows.get(s);if(!el)return;
      const q=watchPrice(quotes.get(s),Date.now()),fallback=saved.get(s);
      el.price.textContent=q?money(q.price):fallback?money(fallback.price):"—";
      el.time.textContent=q?date.format(new Date(q.quoteAt))+" IST":fallback?"Close · "+fallback.day:attempts.has(s)?"No quote":"NSE";
      const v=q?.changePct;
      el.price.append(make("small",v>0?"twUp":v<0?"twDown":"",Number.isFinite(v)?(v>0?"+":"")+v.toFixed(2)+"%":""));
    }
    function reorder(){
      if(mode==="add")return;
      const now=Date.now();
      const ordered=watchOrder(items,quotes,direction,now);
      const pending=direction?items.filter(s=>!attempts.has(s)).length:0;
      progress.textContent=enabled&&pending?(items.length-pending)+"/"+items.length:"";
      for(const [i,s] of ordered.entries()){
        const node=rows.get(s).node;
        if(list.children[i]!==node)list.insertBefore(node,list.children[i]||null);
      }
    }
    function setOrder(value){
      direction=value;
      original.setAttribute("aria-pressed",String(!direction));
      sort.setAttribute("aria-pressed",String(!!direction));
      sort.textContent="% Change "+(direction<0?"↓":direction>0?"↑":"↕");
      sort.setAttribute("aria-label",direction<0?"Highest change first. Show lowest first":"Show highest percentage change first");
      reorder();list.scrollTop=0;schedule();
    }
    sort.onclick=()=>setOrder(direction===-1?1:-1);
    original.onclick=()=>setOrder(0);
    function stop(){clearTimeout(timer);request?.abort();request=null}
    function schedule(ms=100){
      clearTimeout(timer);
      if(panel.open&&mode!=="add"&&!document.hidden&&enabled&&!request)timer=setTimeout(refresh,ms);
    }
    async function refresh(){
      if(!panel.open||panel.isConnected===false||document.hidden||!enabled||request)return;
      const box=list.getBoundingClientRect(),batch=[],now=Date.now();
      for(const [s,row] of rows){
        if(direction){if(quotes.has(s)&&!watchPrice(quotes.get(s),now)){quotes.delete(s);paint(s)}continue}
        const rect=row.node.getBoundingClientRect();
        if(rect.bottom<box.top||rect.top>box.bottom)continue;
        paint(s);
        if(now-(attempts.get(s)||0)>=60000&&batch.length<4)batch.push(s);
      }
      if(direction){
        // Include rows below the fold. Oldest attempts first avoid starving the tail.
        const last=s=>attempts.get(s)||0;
        batch.push(...items.filter(s=>now-last(s)>=60000).sort((a,b)=>last(a)-last(b)).slice(0,4));
        reorder();
      }
      if(!batch.length)return schedule(10000);
      const ctrl=request=new AbortController();
      const limit=setTimeout(()=>ctrl.abort(),30000);
      try{
        const r=await fetch("/api/free-quotes?"+new URLSearchParams({symbols:batch.join(",")}),{cache:"no-store",signal:ctrl.signal});
        if(!r.ok)throw Error();
        const b=await r.json();
        if(ctrl.signal.aborted)return;
        for(const s of batch){
          const q=b.quotes?.[s];
          if(q)quotes.set(s,{...q,open:b.marketOpen!==false});else quotes.delete(s);
        }
      }catch(_){/* Keep dated prices only within their freshness window. */}
      finally{
        clearTimeout(limit);
        if(request===ctrl){
          request=null;
          for(const s of batch){attempts.set(s,Date.now());paint(s)}
          if(direction)reorder();
          schedule(150);
        }
      }
    }
    function save(next){
      try{localStorage.setItem(key,JSON.stringify(next))}
      catch(_){error.textContent="Could not save on this device.";return}
      items=next;render("view");
    }
    function render(next){
      stop();mode=next;error.textContent="";rows.clear();list.replaceChildren();
      const adding=mode==="add",editing=mode==="edit";
      bar.hidden=adding||items.length<2;
      title.textContent=adding?"Add stock":"Watchlist";
      edit.hidden=adding||!items.length;edit.textContent=editing?"Done":"Edit";
      input.hidden=!adding;add.textContent=adding?"Back to watchlist":"+ Add stock";
      const term=input.value.trim().toUpperCase();
      const entries=adding?universe.filter(s=>s.includes(term)&&!items.includes(s)).sort((a,b)=>Number(b.startsWith(term))-Number(a.startsWith(term))).slice(0,60):items;
      if(!entries.length)list.append(make("div","twNote",adding?"No matching stocks to add.":"Your watchlist is empty. Add an NSE stock to follow its price here."));
      for(const s of entries){
        const node=make("div","twRow"),button=make("button","twStock"),name=make("span","twName",s),price=make("span","twPrice"),time=make("small","","NSE");
        name.append(time);button.append(name,price);node.append(button);list.append(node);
        if(adding){price.textContent="＋";button.onclick=()=>save([...items,s]);continue}
        rows.set(s,{node,price,time});paint(s);
        button.onclick=()=>openChart(chartUrl("NSE:"+s,android));
        if(editing){
          const remove=make("button","twRemove","Remove");remove.setAttribute("aria-label","Remove "+s);
          remove.onclick=()=>save(items.filter(x=>x!==s));node.append(remove);
        }
      }
      if(!adding)setOrder(items.length>1?direction:0);else list.scrollTop=0;
    }
    function show(){
      if(panel.open||document.body.dataset.tmPage!=="home"||document.querySelector("dialog[open],.tm-top-editing,.sg-edit-layout"))return;
      try{
        key=window.trinityLedger.preferenceKey?.("SectorRS.drawer.v1")||"SectorRS.drawer.v1";
        items=watchSymbols(JSON.parse(localStorage.getItem(key)||"[]"));
      }catch(_){tab.title="Sign in and allow browser storage to use your watchlist";return}
      const data=window.RS_DATA,day=data?.daily_dates?.at(-1)?.[0];
      saved.clear();quotes.clear();attempts.clear();
      for(const sector of data?.snapshots?.[day]||[]){
        for(const row of sector[6]||[])if(good(row[9]))saved.set(row[0],{day,price:row[9]});
      }
      universe=watchSymbols([...Object.keys(window.PRICE_CHART_INDEX?.symbols||{}),...saved.keys()]).sort();
      direction=0;input.value="";panel.showModal();render("view");close.focus();
    }
    tab.onclick=show;close.onclick=()=>panel.close();
    panel.onclick=e=>{if(e.target===panel&&e.clientX>panel.getBoundingClientRect().right)panel.close()};
    panel.onclose=()=>{stop();list.replaceChildren();rows.clear();items=[]};
    edit.onclick=()=>render(mode==="edit"?"view":"edit");
    add.onclick=()=>{input.value="";render(mode==="add"?"view":"add");if(mode==="add")input.focus()};
    input.oninput=()=>render("add");
    list.onscroll=()=>schedule();
    document.addEventListener("visibilitychange",()=>document.hidden?stop():schedule());
    document.addEventListener("sectorrs:live-quotes",e=>{
      enabled=e.detail?.enabled!==false;
      if(!enabled){stop();quotes.clear();attempts.clear();rows.forEach((_,s)=>paint(s));if(panel.open)reorder()}
      else if(panel.open)schedule();
    });
    document.addEventListener("touchstart",e=>{
      gesture=null;
      if(e.touches.length!==1||document.body.dataset.tmPage!=="home")return;
      const p=e.touches[0];
      if(!panel.open&&(p.clientX>44||e.target.closest("input,select,textarea,canvas,[contenteditable=true]")))return;
      gesture={x:p.clientX,y:p.clientY,closing:panel.open};
    },{passive:true});
    document.addEventListener("touchcancel",()=>{gesture=null});
    document.addEventListener("touchend",e=>{
      const g=gesture;gesture=null;if(!g||e.defaultPrevented||e.touches.length)return;
      const p=e.changedTouches[0];
      if(watchSwipe((p.clientX-g.x)*(g.closing?-1:1),p.clientY-g.y)){
        if(e.cancelable)e.preventDefault();
        if(g.closing)panel.close();else show();
      }
    },{passive:false});
  }
  return {watchOrder,watchPrice,watchSwipe,watchSymbols,chartUrl,mountWatch,emerging,savedNifty,displayEmerging,indexChart,bindCharts};
})();
if(typeof module!=="undefined"&&module.exports)module.exports=trinityMarketHeader;
else if(typeof document!=="undefined"){
  const android=/Android/i.test(navigator.userAgent);
  const openChart=url=>android?window.location.assign(url):window.open(url,"_blank","noopener,noreferrer");
  const bind=()=>trinityMarketHeader.bindCharts(document,android,openChart);
  document.addEventListener("sectorrs:live-quotes",bind);
  document.addEventListener("DOMContentLoaded",()=>{bind();trinityMarketHeader.mountWatch(android,openChart)});
}
