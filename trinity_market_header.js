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
  function buzz(ms=12){
    try{if(!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches)window.navigator?.vibrate?.(ms)}catch{}
  }
  function miniPath(q){
    const end=Date.parse(q?.quoteAt),day=t=>Math.floor((t+19800000)/86400000);
    if(!Array.isArray(q?.minuteBars))return "";
    const pts=q.minuteBars.filter(b=>Array.isArray(b)&&Number.isFinite(b[0])&&b[0]<=end&&day(b[0])===day(end)&&good(b[1])).slice(-375);
    if(pts.length<2)return "";
    const first=pts[0][0],span=pts.at(-1)[0]-first;
    if(span<=0)return "";
    const values=pts.map(p=>p[1]),lo=Math.min(...values),range=Math.max(...values)-lo;
    return pts.map(([t,v],i)=>(i?"L":"M")+(1+78*(t-first)/span).toFixed(1)+" "+(range?29-26*(v-lo)/range:16).toFixed(1)).join("");
  }
  function moved(items,s,to){
    const copy=items.slice(),from=copy.indexOf(s);
    if(from>=0&&to>=0&&to<items.length){copy.splice(from,1);copy.splice(to,0,s)}
    return copy;
  }
  function dayPnl(a,dates){
    const out=new Map();
    if(!iso(a?.inception)||!Array.isArray(a.marks)||!Array.isArray(a.transactions))return out;
    const sessions=new Map(dates.map((d,i)=>[d,i]));
    const flows=a.transactions.filter(t=>["capital","deposit","withdraw"].includes(t.type));
    if(!flows.some(t=>t.type==="capital"&&t.date<=a.inception)||flows.some(t=>!Number.isSafeInteger(t.amount)||!iso(t.date)))return out;
    let prev=null;
    for(const mark of a.marks){
      const d=mark.date;
      if(!iso(d)||!Number.isSafeInteger(mark.equity)||d<a.inception||(prev&&d<=prev.date))return new Map();
      if(prev?sessions.has(prev.date)&&sessions.get(d)===sessions.get(prev.date)+1:d===a.inception){
        const cash=flows.reduce((v,t)=>t.date<=d&&(!prev||t.date>prev.date)?v+(t.type==="withdraw"?-t.amount:t.amount):v,0);
        out.set(d,mark.equity-(prev?.equity||0)-cash);
      }
      prev=mark;
    }
    return out;
  }
  function calendar(host,a){
    const days=dayPnl(a,window.PRICE_CHART_INDEX?.dates||window.RS_DATA?.daily_dates?.map(r=>r[0])||[]);
    const el=(tag,text,cls="")=>{const n=document.createElement(tag);n.className=cls;n.textContent=text;if(tag==="button")n.type="button";return n};
    host.classList.add("twCalendar");
    if(!days.size){host.append(el("p","Waiting for verified daily P&L."));return}
    const keys=[...days.keys()],first=keys[0].slice(0,7),last=keys.at(-1).slice(0,7);
    let month=last;
    const money=v=>(v<0?"−":v>0?"+":"")+"₹"+(Math.abs(v)/100).toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2});
    const controls=el("div","","twMonths"),back=el("button","‹"),next=el("button","›"),title=el("b",""),grid=el("div","","twDays"),detail=el("p","","twDetail");
    back.setAttribute("aria-label","Previous month");next.setAttribute("aria-label","Next month");detail.setAttribute("aria-live","polite");
    controls.append(back,title,next);host.append(controls,grid,detail,el("small","Verified closes · Cash transfers excluded · Blank dates have no daily result."));
    function draw(){
      const base=new Date(month+"-01T00:00:00Z"),year=base.getUTCFullYear(),m=base.getUTCMonth();
      title.textContent=base.toLocaleDateString("en-GB",{month:"long",year:"numeric",timeZone:"UTC"});
      back.disabled=month===first;next.disabled=month===last;
      grid.replaceChildren();
      for(const name of ["Mo","Tu","We","Th","Fr","Sa","Su"])grid.append(el("span",name));
      for(let i=0;i<(base.getUTCDay()+6)%7;i++)grid.append(el("span",""));
      const dates=keys.filter(d=>d.startsWith(month)),peak=Math.max(1,...dates.map(d=>Math.abs(days.get(d))));
      detail.textContent=dates.length?"Total for "+dates.length+" recorded day"+(dates.length===1?"":"s")+" · "+money(dates.reduce((sum,d)=>sum+days.get(d),0)):"No verified daily results";
      let selected;
      for(let i=1;i<=new Date(Date.UTC(year,m+1,0)).getUTCDate();i++){
        const d=month+"-"+String(i).padStart(2,"0"),v=days.get(d);
        if(v===undefined){grid.append(el("span",i));continue}
        const cell=el("button",i),label=d+" · "+money(v);
        cell.title=label;cell.setAttribute("aria-label",label);
        cell.style.background=v===0?"#e6eceb":"rgba("+(v>0?"21,164,107":"228,72,84")+","+(0.14+0.34*Math.abs(v)/peak)+")";
        cell.append(el("b",v>0?"+":v<0?"−":"="));
        cell.onclick=()=>{selected?.removeAttribute("aria-pressed");cell.setAttribute("aria-pressed","true");selected=cell;detail.textContent=label;buzz()};
        grid.append(cell);
      }
    }
    function shift(n){const d=new Date(month+"-01T00:00:00Z");d.setUTCMonth(d.getUTCMonth()+n);month=d.toISOString().slice(0,7);draw();buzz()}
    back.onclick=()=>shift(-1);next.onclick=()=>shift(1);draw();
  }
  function swipePage(page,dx){
    const market=["overview","breadth","sectors","rotation","stocks"].includes(page);
    const portfolio=["account","holdings","performance","basket","transactions","cash"].includes(page);
    if(market)return dx<0?3:0;
    return (page==="home"&&dx<0)||(portfolio&&dx>0)?1:null;
  }
  function bookmarkPosition(x,y,width,height){
    const w=Math.max(1,width-32),h=Math.max(1,height-50);
    return {x:Math.max(0,Math.min(1,x/w)),y:Math.max(0,Math.min(1,y/h))};
  }
  function movableTab(tab,show,cancelSwipe){
    const key=()=>window.trinityLedger.preferenceKey?.("SectorRS.bookmark.v1")||"SectorRS.bookmark.v1";
    let hold=null,block=false,position=null;
    function place(p){
      position=p;
      tab.style.left=p?"calc("+100*p.x+"% - "+32*p.x+"px)":"0px";
      tab.style.top=p?"clamp(env(safe-area-inset-top, 0px), calc("+100*p.y+"% - "+50*p.y+"px), calc(100% - 50px - env(safe-area-inset-bottom, 0px)))":"42%";
      tab.style.borderRadius=!p||p.x===0?"0 14px 14px 0":p.x===1?"14px 0 0 14px":"14px";
    }
    function restore(){
      try{
        const p=JSON.parse(localStorage.getItem(key())||"null");
        place([p?.x,p?.y].every(v=>Number.isFinite(v)&&v>=0&&v<=1)?p:null);
      }catch{place(null)}
    }
    restore();
    window.addEventListener?.("trinityPreferences",restore);
    tab.oncontextmenu=e=>e.preventDefault();
    tab.onpointerdown=e=>{
      if(!e.isPrimary||e.button!==0||hold)return;
      block=false;
      const r=tab.getBoundingClientRect();
      tab.setPointerCapture(e.pointerId);
      hold={id:e.pointerId,x:e.clientX,y:e.clientY,dx:e.clientX-r.left,dy:e.clientY-r.top,start:position};
      hold.timer=setTimeout(()=>{
        hold.drag=true;block=true;cancelSwipe();buzz(20);tab.dataset.moving="true";
      },350);
    };
    tab.onpointermove=e=>{
      if(!hold||hold.id!==e.pointerId)return;
      if(!hold.drag){
        if(Math.hypot(e.clientX-hold.x,e.clientY-hold.y)>10){clearTimeout(hold.timer);block=true}
        return;
      }
      place(bookmarkPosition(e.clientX-hold.dx,e.clientY-hold.dy,window.innerWidth,window.innerHeight));
    };
    tab.onlostpointercapture=tab.onpointercancel=tab.onpointerup=e=>{
      if(!hold||hold.id!==e.pointerId)return;
      clearTimeout(hold.timer);
      if(hold.drag){
        if(e.type!=="pointerup")place(hold.start);
        else if(position)try{localStorage.setItem(key(),JSON.stringify(position))}catch{}
      }
      hold=null;delete tab.dataset.moving;
    };
    tab.onclick=e=>{
      if(block&&e?.detail!==0){block=false;return}
      show();
    };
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
#twList .twSpark{width:23%;max-width:86px;flex-shrink:0}
#twList .twSpark svg{width:100%;display:block}
#twList .twRS{font-weight:650;color:#226453;white-space:nowrap}
#twList .twName{flex:1}
#twList .twRow{touch-action:pan-y}
#twList .twGrip{touch-action:none;cursor:grab;width:34px;color:#376357;font-size:20px;user-select:none}
#twList .twDragging{background:#e2f2ea;opacity:.65}
#twList .twDrop{box-shadow:inset 0 -3px #26755f}
#twList .twUndo{background:#174f41;color:white;border-radius:12px;padding:0 14px;margin:8px 14px 0}
#twList .twRemove{font-size:13px}

#twList .twStock small{font-size:11px}
#tmNav>strong[role=button]{cursor:pointer}
#tmNav>strong[role=button]::after{content:"";width:14px;height:14px;flex:none;background:radial-gradient(circle at 40% 40%,transparent 31%,currentColor 34% 45%,transparent 48%),linear-gradient(45deg,transparent 42%,currentColor 43% 57%,transparent 58%) right bottom/45% 45% no-repeat}
@media(max-width:360px){#tmNav>strong[role=button]::after{display:none}}
#uni .twMonths,#uni .twDays{display:grid;align-items:center;text-align:center;gap:4px}
#uni .twMonths{grid-template-columns:44px 1fr 44px;margin:8px 0 12px}
#uni .twDays{grid-template-columns:repeat(7,minmax(0,1fr));color:#74817c;font-size:12px}
#uni .twCalendar button{margin:0;padding:0;min-width:0;width:100%;height:42px;border-radius:11px;border:0;color:#18372d;background:#edf3f0;font-weight:650;box-shadow:none}
#uni .twDays button b{display:block;font-size:11px;line-height:11px}
#uni .twDays button[aria-pressed]{outline:2px solid #18483a}
#uni .twMonths button{font-size:22px}
#uni .twMonths button:disabled{opacity:.35}
#uni .twDetail{color:#174937;font-weight:650;font-variant-numeric:tabular-nums}
#twTab{display:none;position:fixed;left:0;top:42%;z-index:850;border:1px solid #fff;border-left:none;background:#175847;color:white;width:32px;height:50px;min-width:0;box-sizing:border-box;padding:0;border-radius:0 14px 14px 0;box-shadow:0 3px 14px #143c3422;touch-action:none;user-select:none;-webkit-touch-callout:none;cursor:grab}
#twTab[data-moving=true]{cursor:grabbing;background:#117659;box-shadow:0 0 0 5px #21896533,0 5px 14px #143c3455}
#twTab svg{pointer-events:none}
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
#twList .twSortBar{display:flex;align-items:center;justify-content:space-between;gap:4px;padding:0 14px 10px;flex-wrap:wrap;flex:none}
#twList .twSortBar button{font-size:13px;font-weight:650;color:#195747;padding:0 10px;border-radius:13px;background:#ffffffd9;border:1px solid #c9dfd6}
#twList .twSortBar button:disabled{opacity:1;color:#61736e;cursor:default}
#twList .twSortBar button:last-child:not(:disabled){background:#175847;color:white}
#twList .twSortBar button:last-child[aria-pressed="true"]{background:#106b52;color:white}
#twList .twSortBar button[aria-pressed="true"]{background:#d9eee5;color:#115941}
#twList .twProgress{font-size:11px;color:#506860;font-variant-numeric:tabular-nums}
#twList .twScroll{overflow-anchor:none;min-height:0;flex:1;overflow:auto;overscroll-behavior:contain;background:#ffffffbd;border-radius:18px;padding:0 14px;margin:0 12px}
#twList .twRow{display:flex;align-items:center;border-bottom:1px solid #153c3014;gap:6px}
#twList .twStock{flex:1;display:flex;align-items:center;justify-content:space-between;text-align:left;gap:8px;padding:14px 0;min-width:0;font-weight:700;font-size:clamp(13px,3.6vw,16px)}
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
    tab.id="twTab";tab.title="Open watchlist · Hold and drag to move";tab.setAttribute("aria-label",tab.title);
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
      const q=watchPrice(quotes.get(s),Date.now()),fallback=good(saved.get(s)?.price)?saved.get(s):null;
      el.price.textContent=q?money(q.price):fallback?money(fallback.price):"—";
      el.time.textContent=q?date.format(new Date(q.quoteAt))+" IST":fallback?"Close · "+fallback.day:attempts.has(s)?"No quote":"NSE";
      const v=q?.changePct;
      if(el.lastQuote!==q){
        el.lastQuote=q;
        const path=miniPath(q),color=v<0?"#b54558":v>0?"#178060":"#70827c";
        el.spark.innerHTML=path?'<svg viewBox="0 0 80 32" role="img" aria-label="Intraday price"><path d="'+path+'" stroke="'+color+'" fill="none" stroke-width="1.6" stroke-linejoin="round"/></svg>':"";
      }
      el.price.append(make("small",v>0?"twUp":v<0?"twDown":"",Number.isFinite(v)?(v>0?"+":"")+v.toFixed(2)+"%":""));
    }
    function reorder(){
      if(mode==="add"||mode==="search")return;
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
    sort.onclick=()=>{if(mode==="edit")render("view");setOrder(direction===-1?1:-1);buzz()};
    original.onclick=()=>setOrder(0);
    function stop(){clearTimeout(timer);request?.abort();request=null}
    function schedule(ms=100){
      clearTimeout(timer);
      if(panel.open&&mode!=="add"&&mode!=="search"&&!document.hidden&&enabled&&!request)timer=setTimeout(refresh,ms);
    }
    async function refresh(){
      if(mode==="search"||mode==="add"||!panel.open||panel.isConnected===false||document.hidden||!enabled||request)return;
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
    let removed=null;
    const undo=make("button","twUndo");undo.hidden=true;panel.append(undo);
    function discard(s){
      const scroll=list.scrollTop,index=items.indexOf(s);if(index<0)return;
      if(save(items.filter(x=>x!==s))){
        list.scrollTop=scroll;removed={s,index};undo.textContent=s+" removed · Undo";undo.hidden=false;buzz(22);
      }
    }
    undo.onclick=()=>{
      if(!removed)return;
      const next=items.slice();next.splice(removed.index,0,removed.s);save(next);
    };
    function gripFor(s,node){
      const grip=make("button","twGrip","⠿");grip.setAttribute("aria-label","Drag "+s+" or use arrow keys to reorder");
      let drag;
      function move(to){
        const scroll=list.scrollTop;
        if(save(moved(items,s,to),"edit")){
          list.scrollTop=scroll;
          rows.get(s)?.node.querySelector(".twGrip")?.focus({preventScroll:true});
        }
      }
      grip.onkeydown=e=>{
        if(!["ArrowUp","ArrowDown"].includes(e.key))return;
        e.preventDefault();move(items.indexOf(s)+(e.key==="ArrowUp"?-1:1));
      };
      grip.onpointerdown=e=>{
        if(!e.isPrimary||e.button!==0)return;
        e.preventDefault();gesture=null;grip.setPointerCapture(e.pointerId);
        drag={id:e.pointerId,y:e.clientY,to:s};node.classList.add("twDragging");buzz();
        function track(){
          if(!drag||!panel.open||!node.isConnected)return;
          const r=list.getBoundingClientRect();
          if(drag.y<r.top+28)list.scrollTop-=7;
          else if(drag.y>r.bottom-28)list.scrollTop+=7;
          const target=document.elementFromPoint(r.left+r.width/2,Math.max(r.top+4,Math.min(r.bottom-4,drag.y)))?.closest(".twRow");
          if(target&&target!==drag.target&&rows.has(target.dataset.symbol)){
            drag.target?.classList.remove("twDrop");drag.target=target;drag.to=target.dataset.symbol;
            target.classList.add("twDrop");
          }
          drag.frame=requestAnimationFrame(track);
        }
        track();
      };
      grip.onlostpointercapture=grip.onpointercancel=grip.onpointerup=e=>{
        if(!drag||drag.id!==e.pointerId)return;
        cancelAnimationFrame(drag.frame);node.classList.remove("twDragging");drag.target?.classList.remove("twDrop");
        const to=drag.to;drag=null;
        if(e.type==="pointerup"&&to!==s)move(items.indexOf(to));
      };
      return grip;
    }
    const brand=document.querySelector("#tmNav > strong");
    if(brand){
      brand.setAttribute("role","button");brand.tabIndex=0;brand.title="Search stocks (Ctrl + K)";
      brand.setAttribute("aria-label","Trinity Momentum · Search stocks");
      brand.onclick=()=>show(true);
      brand.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();show(true)}};
    }
    document.addEventListener("keydown",e=>{
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"&&!panel.open){e.preventDefault();show(true)}
    });
    function save(next,after="view"){
      try{localStorage.setItem(key,JSON.stringify(next))}
      catch(_){error.textContent="Could not save on this device.";return}
      items=next;removed=null;undo.hidden=true;render(after);buzz();return true;
    }
    function render(next){
      stop();mode=next;error.textContent="";rows.clear();list.replaceChildren();
      const searching=mode==="search",adding=mode==="add"||searching,editing=mode==="edit";
      if(editing)direction=0;
      if(adding||editing)undo.hidden=true;
      bar.hidden=adding;
      original.disabled=sort.disabled=items.length<2;
      title.textContent=searching?"Search stocks":adding?"Add stock":"Watchlist";
      edit.hidden=adding||!items.length;edit.textContent=editing?"Done":"Edit";
      input.hidden=!adding;add.textContent=searching?"Close search":adding?"Back to watchlist":"+ Add stock";
      const term=input.value.trim().toUpperCase();
      const entries=adding?universe.filter(s=>s.includes(term)&&(searching||!items.includes(s))).sort((a,b)=>Number(b.startsWith(term))-Number(a.startsWith(term))).slice(0,60):items;
      if(!entries.length)list.append(make("div","twNote",adding?"No matching stocks to add.":"Your watchlist is empty. Add an NSE stock to follow its price here."));
      for(const s of entries){
        const node=make("div","twRow"),button=make("button","twStock"),name=make("span","twName",s),price=make("span","twPrice"),time=make("small","","NSE");
        node.dataset.symbol=s;
        const ref=saved.get(s),rs=make("small","twRS",Number.isFinite(ref?.rs)?"RS "+ref.rs.toFixed(1):"RS —");
        rs.title="Daily relative strength · "+(ref?.day||"unavailable");
        name.append(rs);
        name.append(time);button.append(name,price);node.append(button);list.append(node);
        if(searching){
          price.textContent=good(ref?.price)?money(ref.price)+" ↗":"Chart ↗";
          time.textContent=good(ref?.price)?"Close · "+ref.day:"NSE";
          button.onclick=()=>{buzz();openChart(chartUrl("NSE:"+s,android))};continue;
        }
        if(adding){price.textContent="＋";button.onclick=()=>save([...items,s]);continue}
        const spark=make("span","twSpark");
        if(!editing)button.insertBefore(spark,price);
        rows.set(s,{node,price,time,spark});paint(s);
        button.onclick=()=>openChart(chartUrl("NSE:"+s,android));
        if(editing){
          const remove=make("button","twRemove","Remove");remove.setAttribute("aria-label","Remove "+s);
          remove.onclick=()=>discard(s);node.append(remove);node.insertBefore(gripFor(s,node),button);
        }
      }
      if(!adding)setOrder(items.length>1?direction:0);else list.scrollTop=0;
    }
    function show(search=false){
      if(panel.open||(!search&&document.body.dataset.tmPage!=="home")||document.querySelector("dialog[open],.tm-top-editing,.sg-edit-layout"))return;
      try{
        key=window.trinityLedger.preferenceKey?.("SectorRS.drawer.v1")||"SectorRS.drawer.v1";
        items=watchSymbols(JSON.parse(localStorage.getItem(key)||"[]"));
      }catch(_){tab.title="Sign in and allow browser storage to use your watchlist";return}
      const data=window.RS_DATA,day=data?.daily_dates?.at(-1)?.[0];
      saved.clear();quotes.clear();attempts.clear();
      for(const sector of data?.snapshots?.[day]||[]){
        for(const row of sector[6]||[])if(good(row[9])||Number.isFinite(row[1]))saved.set(row[0],{day,price:row[9],rs:row[1]});
      }
      universe=watchSymbols([...Object.keys(window.PRICE_CHART_INDEX?.symbols||{}),...saved.keys()]).sort();
      direction=0;input.value="";removed=null;undo.hidden=true;panel.showModal();render(search?"search":"view");(search?input:close).focus();buzz();
    }
    movableTab(tab,()=>show(),()=>{gesture=null});close.onclick=()=>panel.close();
    panel.onclick=e=>{if(e.target===panel&&e.clientX>panel.getBoundingClientRect().right)panel.close()};
    panel.onclose=()=>{stop();list.replaceChildren();rows.clear();items=[]};
    edit.onclick=()=>render(mode==="edit"?"view":"edit");
    add.onclick=()=>{if(mode==="search"){panel.close();return}input.value="";render(mode==="add"?"view":"add");if(mode==="add")input.focus()};
    input.oninput=()=>render(mode==="search"?"search":"add");
    list.onscroll=()=>schedule();
    document.addEventListener("visibilitychange",()=>document.hidden?stop():schedule());
    document.addEventListener("sectorrs:live-quotes",e=>{
      enabled=e.detail?.enabled!==false;
      if(!enabled){stop();quotes.clear();attempts.clear();rows.forEach((_,s)=>paint(s));if(panel.open)reorder()}
      else if(panel.open)schedule();
    });
    document.addEventListener("touchstart",e=>{
      gesture=null;
      if(e.touches.length!==1||e.target.closest(".twGrip,input,textarea,select,canvas,[contenteditable=true]"))return;
      if(e.target.closest("#twTab")&&e.touches[0].clientX>44)return;
      const p=e.touches[0],page=document.body.dataset.tmPage;
      if(panel.open){
        const row=mode==="view"&&e.target.closest(".twRow");
        gesture={x:p.clientX,y:p.clientY,closing:true,row};
        return;
      }
      if(document.querySelector("dialog[open],.tm-top-editing,.sg-edit-layout"))return;
      if(page==="home"&&p.clientX<=44){gesture={x:p.clientX,y:p.clientY};return}
      if(p.clientX<28||p.clientX>window.innerWidth-28||e.target.closest("#tmNav,#tmSub,table,[role=slider],video"))return;
      for(let n=e.target;n&&n!==document.body;n=n.parentElement){
        if(n.scrollWidth>n.clientWidth+2&&/auto|scroll/.test(getComputedStyle(n).overflowX))return;
      }
      gesture={x:p.clientX,y:p.clientY,page};
    },{passive:true});
    document.addEventListener("touchcancel",()=>{gesture=null});
    document.addEventListener("touchend",e=>{
      const g=gesture;gesture=null;if(!g||e.defaultPrevented||e.touches.length)return;
      const p=e.changedTouches[0],dx=p.clientX-g.x,dy=p.clientY-g.y;
      if(g.page){
        if(document.body.dataset.tmPage!==g.page||Math.abs(dx)<84||!watchSwipe(Math.abs(dx),dy))return;
        const dest=swipePage(g.page,dx);
        if(dest===null)return;
        if(e.cancelable)e.preventDefault();
        document.querySelectorAll("#tmNav nav button")[dest]?.click();buzz();return;
      }
      if(!watchSwipe(dx*(g.closing?-1:1),dy))return;
      if(e.cancelable)e.preventDefault();
      if(g.row){if(dx<=-80&&mode==="view")discard(g.row.dataset.symbol);return}
      if(g.closing)panel.close();else show();
    },{passive:false});
  }
  return {bookmarkPosition,movableTab,calendar,dayPnl,swipePage,miniPath,moved,watchOrder,watchPrice,watchSwipe,watchSymbols,chartUrl,mountWatch,emerging,savedNifty,displayEmerging,indexChart,bindCharts};
})();
if(typeof module!=="undefined"&&module.exports)module.exports=trinityMarketHeader;
else if(typeof document!=="undefined"){
  const android=/Android/i.test(navigator.userAgent);
  const openChart=url=>android?window.location.assign(url):window.open(url,"_blank","noopener,noreferrer");
  const bind=()=>trinityMarketHeader.bindCharts(document,android,openChart);
  document.addEventListener("sectorrs:live-quotes",bind);
  document.addEventListener("DOMContentLoaded",()=>{bind();trinityMarketHeader.mountWatch(android,openChart)});
}
