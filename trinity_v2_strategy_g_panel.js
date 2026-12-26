/* Strategy G: local manual trade tracker. No order execution. */
(function(){
  "use strict";
  const KEY="SectorRS.trinityV2.strategyG.v1";
  const validDate=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x+"T00:00:00Z"))&&new Date(x+"T00:00:00Z").toISOString().slice(0,10)===x;
  const today=()=>new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date()).filter(x=>x.type!=="literal").reduce((o,x)=>(o[x.type]=x.value,o),{});
  function todayISO(){const d=today();return d.year+"-"+d.month+"-"+d.day;}
  const empty=()=>({version:1,slots:[null,null,null],sold:[],riskBase:{offset:0,streak:0,trigger:null}});
  // Existing v1 holdings are preserved; older sales have no known P&L.
  function riskFor(state,sessions,asof){
    const base=state.riskBase||(state.sold.length===0?{offset:0,streak:0,trigger:null}:null);
    const unknown=reason=>({known:false,reason,streak:null,remaining:null,weight:null});
    if(!base)return unknown("Initialize from your actual trade history");
    if(!Number.isInteger(base.offset)||base.offset<0||base.offset>state.sold.length||!Number.isInteger(base.streak)||base.streak<0||base.streak>4||!(base.trigger===null||validDate(base.trigger)))return unknown("Invalid sizing history");
    const dates=[...new Set(sessions)].filter(validDate).sort();
    const i=dates.indexOf(asof);
    if(i<0)return unknown("Completed-session calendar unavailable");
    let streak=base.streak,trigger=base.trigger;
    for(const sale of state.sold.slice(base.offset)){
      if(!Number.isFinite(sale.netPnl)||!validDate(sale.date))return unknown("Sale P&L missing");
      if(sale.date>asof||!dates.includes(sale.date))return unknown("Sale session not yet verified");
      streak=sale.netPnl<0?streak+1:0;
      if(streak>=5){trigger=sale.date;streak=0;}
    }
    let remaining=0;
    if(trigger!==null){
      const t=dates.indexOf(trigger);
      if(t<0||t>i)return unknown("Trigger session unavailable");
      remaining=Math.max(0,10-(i-t));
    }
    return {known:true,streak,trigger,remaining,weight:remaining>0?1/6:1/3};
  }
  function validate(x){
    if(!x||x.version!==1||!Array.isArray(x.slots)||x.slots.length!==3||!Array.isArray(x.sold))throw Error("Saved positions invalid");
    const seen=new Set(),sectors=new Set();
    for(const r of x.slots){
      if(r===null)continue;
      if(!r||typeof r.symbol!=="string"||!r.symbol||typeof r.sector!=="string"||!r.sector||!validDate(r.bought)||seen.has(r.symbol)||sectors.has(r.sector))throw Error("Saved holdings invalid");
      seen.add(r.symbol);sectors.add(r.sector);
    }
    if(x.sold.some(r=>!r||typeof r.symbol!=="string"||!validDate(r.date)))throw Error("Saved sale history invalid");
    return x;
  }
  function suggestions(state,data){
    const symbols=new Set(state.slots.filter(Boolean).map(r=>r.symbol));
    const sectors=new Set(state.slots.filter(Boolean).map(r=>r.sector));
    // Manual replacement must be a different stock for this completed
    // session; future sessions can recommend the sold name again.
    const sold=new Set(state.sold.filter(r=>r.date>=data.date).map(r=>r.symbol));
    return state.slots.map(held=>{
      if(held)return null;
      const r=(data.ranked||[]).find(x=>!symbols.has(x.symbol)&&!sectors.has(x.sector)&&!data.adjustedSymbols?.includes(x.symbol)&&(data.prices?.[x.symbol]?.fresh||(data.preview===true&&data.prices?.[x.symbol]?.previewAvailable)));
      if(!r)return null;
      symbols.add(r.symbol);sectors.add(r.sector);return r;
    });
  }
  function signal(held,data,usable){return window.trinityV2Signal.signal(held,data,usable);}
  function explanation(r){
    const q=r?.reason;
    if(!q||!q.parts)return null;
    const n=(x,d=1)=>Number.isFinite(x)?x.toFixed(d):"—";
    const pct=x=>Number.isFinite(x)?(x>0?"+":"")+x.toFixed(2)+"%":"—";
    const cr=q.cleanRunner||{},sc=q.sectorChecks||{};
    const state=r.state==="ready"?"Ready · strict scanner confirmation":
      r.state==="emerging"&&r.earlyPlan?"Early plan · emerging sector":
      r.state==="watch"?"Watch · sector confirmed, strict setup not ready":
      r.state==="emerging"?"Emerging · sector not fully confirmed":
      "Independent · exceptional stock RS, sector not confirmed";
    const lines=[
      ["Relative strength",n(r.rs)+" / 100 · minimum "+(r.state==="independent"?"90":"80")],
      ["Sector participation",Number.isFinite(q.moved)&&Number.isFinite(q.peers)?q.moved+"/"+q.peers+" peers gained ≥3% over prior 5 sessions and were above EMA20":"Unavailable"],
      ["Sector confirmation",q.sectorConfirmed===true?"Confirmed":q.sectorConfirmed===false?"Not fully confirmed":"Unavailable"],
      ["Peer strength",n(q.sectorRS)+" RS · "+n(q.health)+"% above EMA20"],
      ["5-session returns","Stock "+pct(q.stock5)+" · sector "+pct(q.sector5)],
      ["EMA respect",n(q.held20,0)+"/20 closes above or at EMA20 · "+n(q.held10,0)+"/20 at or above EMA10"],
      ["Distance from EMA20",pct(q.distance)],
      ["Historical EMA20 trend",Number.isFinite(cr.days)&&Number.isFinite(cr.held)?n(cr.held,0)+"/"+n(cr.days,0)+" closes at/above EMA20":"Unavailable"],
      ["Historical exit frequency",Number.isFinite(cr.rate)?n(cr.rate)+" EMA20 breaks per 100 eligible transition opportunities":"Unavailable"],
      ["52-week high",n(q.offHigh,2)+"% below high"],
      ["Pivot strength","Monthly R1 "+pct(q.vsMonth)+" · yearly R1 "+pct(q.vsYear)],
      ["Scanner setup",q.entryType||"Unavailable"]
    ];
    return {state,lines,parts:[["Sector & peers",q.parts.peers,25],["Relative strength",q.parts.rs,40],["EMA20 persistence",q.parts.respect,20],["Trend stability",q.parts.stability,15],["Macro adjustment",q.parts.macro,null]],blockers:Array.isArray(q.blockers)?q.blockers:[],sectorFailures:Array.isArray(sc.failures)?sc.failures:[],rank:r.rank,score:r.priority};
  }
  // Actual executions are private browser data; no broker orders or model changes.
  function fillTotals(fills){
    if(!Array.isArray(fills)||!fills.length)return null;
    let quantity=0,paise=0;
    for(const f of fills){
      if(!Number.isSafeInteger(f.quantity)||f.quantity<=0||!Number.isSafeInteger(f.pricePaise)||f.pricePaise<=0)return null;
      quantity+=f.quantity;paise+=f.quantity*f.pricePaise;
      if(!Number.isSafeInteger(quantity)||!Number.isSafeInteger(paise))return null;
    }
    return {quantity,cost:paise/100,average:paise/100/quantity};
  }
  function parseFills(raw){
    const groups=new Map();
    for(const line of raw.split(/[;\n]+/).map(s=>s.trim()).filter(Boolean)){
      const m=line.match(/^([A-Z0-9][A-Z0-9&._-]{0,39})\s*,\s*(\d+)\s*,\s*(\d+(?:\.\d{1,2})?)$/i);
      if(!m)throw Error("Use SYMBOL,quantity,price; one fill per semicolon.");
      const symbol=m[1].toUpperCase(),f={quantity:Number(m[2]),pricePaise:Math.round(Number(m[3])*100)};
      if(!fillTotals([f]))throw Error("Invalid quantity or price for "+symbol);
      if(!groups.has(symbol))groups.set(symbol,[]);groups.get(symbol).push(f);
    }
    if(!groups.size)throw Error("No fills entered.");
    for(const fs of groups.values())if(!fillTotals(fs))throw Error("Invalid fill total.");
    return groups;
  }
  function applyPrivateFills(state,payload,today){
    const sep=payload.indexOf("~"),date=payload.slice(0,sep);
    if(sep<0||!validDate(date)||date>today)throw Error("Invalid private import date.");
    const groups=parseFills(payload.slice(sep+1));
    const next=JSON.parse(JSON.stringify(validate(state)));
    if(next.privateFillImport===payload)return null;
    for(const [symbol,fills] of groups){
      const h=next.slots.find(x=>x?.symbol===symbol);
      if(!h||h.sellSignal||h.bought>date||(h.signalDate&&h.signalDate>date)||next.sold.some(s=>s.symbol===symbol&&s.date>=date))throw Error("Private import conflicts with saved holding: "+symbol);
      if(h.actualFills?.length&&JSON.stringify(h.actualFills)!==JSON.stringify(fills))throw Error("Existing executions differ: "+symbol);
      h.actualFills=fills;h.bought=date;
    }
    next.privateFillImport=payload;
    return validate(next);
  }

  // Display-only session price movement; no ledger or execution changes.
  const returnDate=new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"});
  function istDate(t){const p=Object.fromEntries(returnDate.formatToParts(t).map(x=>[x.type,x.value]));return p.year+"-"+p.month+"-"+p.day;}
  function dailyMark(p,q,day,opened,now=Date.now()){
    if(!p?.fresh||!Number.isFinite(p.close)||p.close<=0||!Number.isFinite(q?.price)||q.price<=0)return null;
    const t=Date.parse(q.quoteAt),age=(now-t)/1000;
    if(!Number.isFinite(t)||age< -5||age>(opened?180:7*86400)||!/^\d{4}-\d{2}-\d{2}$/.test(day||""))return null;
    const session=istDate(t);
    if((opened&&session!==istDate(now))||session<day||(Date.parse(session)-Date.parse(day))/86400000>7)return null;
    let prior=p.close,price=q.price;
    if(session===day){if(opened||!Number.isFinite(p.changePct)||p.changePct<=-100)return null;prior=p.close/(1+p.changePct/100);price=p.close;}
    return {pct:100*(price/prior-1),prior,session,t};
  }
  function basketMark(rows,held){
    const available=rows.filter(x=>x.mark);
    if(!rows.length||available.length!==rows.length||new Set(available.map(x=>x.mark.session)).size!==1)return {pct:null,count:available.length,weighted:false};
    const weighted=held&&rows.every(x=>Number.isFinite(x.quantity)&&x.quantity>0);
    const weights=rows.map(x=>weighted?x.quantity*x.mark.prior:1);
    return {pct:rows.reduce((a,x,i)=>a+x.mark.pct*weights[i],0)/weights.reduce((a,v)=>a+v,0),count:rows.length,weighted,t:Math.min(...rows.map(x=>x.mark.t)),session:rows[0].mark.session};
  }
  function mount(){
    const bar=document.querySelector(".top-bar");if(!bar)return;
    const section=document.createElement("section");section.id="strategyGPanel";section.className="card";
    const style=document.createElement("style");
    style.textContent="#strategyGPanel{margin:0 0 14px;padding:14px 16px;border:1px solid #303d50;border-radius:14px;background:linear-gradient(145deg,#151f30,#101721 65%);box-shadow:0 5px 18px #0003;color:#e6edf3}\n#strategyGPanel .sg-head{display:flex;align-items:center;gap:8px 12px;flex-wrap:wrap;margin-bottom:12px}\n#strategyGPanel .sg-head h2{margin:0;font-size:15px;letter-spacing:.055em;color:#f0f5ff;font-weight:800}\n#strategyGPanel .sg-head .sg-meta{font-size:11px;font-weight:600}\n#strategyGPanel .sg-head .sg-meta:last-child{margin-left:auto}\n#strategyGPanel .sg-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;align-items:stretch}\n#strategyGPanel .sg-card{position:relative;isolation:isolate;background:linear-gradient(155deg,#1b2839,#101824 82%);border:1px solid #354359;border-radius:11px;padding:13px;min-width:0;display:flex;flex-direction:column;gap:7px;box-shadow:0 3px 10px #0002;transition:border-color .15s}\n#strategyGPanel .sg-card:hover{border-color:#637c9a}\n#strategyGPanel .sg-card:has(.sg-hold){border-color:#28583e}\n#strategyGPanel .sg-card:has(.sg-sell){border-color:#81414a}\n#strategyGPanel .sg-card:has(.sg-buy){border-color:#365d8b}\n#strategyGPanel .sg-name{font-size:clamp(15px,2.2vw,24px);line-height:1.1;font-weight:800;overflow-wrap:anywhere;color:#f2f6fd;letter-spacing:-.025em}\n#strategyGPanel .sg-top{display:flex;gap:5px;align-items:center;justify-content:space-between;flex-wrap:wrap}\n#strategyGPanel .sg-top>.sg-meta{border:1px solid #43526a;border-radius:6px;background:#263448;color:#d9e5f8;padding:4px 7px;font-size:11px;font-weight:750;font-variant-numeric:tabular-nums}\n#strategyGPanel .sg-meta{color:#a6b3c5;font-size:11px;line-height:1.35;overflow-wrap:anywhere}\n#strategyGPanel .sg-price{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px;padding:8px 0;margin-top:2px;border-top:1px solid #ffffff12;border-bottom:1px solid #ffffff12;font-variant-numeric:tabular-nums}\n#strategyGPanel .sg-price>span{display:flex;flex-direction:column;gap:3px;font-size:13px;font-weight:700;color:#e8eff9;overflow-wrap:anywhere}\n#strategyGPanel .sg-price .sg-meta{font-size:10px;font-weight:500;color:#a6b3c5}\n#strategyGPanel .sg-status{text-align:center;border-radius:7px;padding:8px 4px;font-size:14px;font-weight:800;letter-spacing:.07em;margin-top:auto;border:1px solid transparent}\n#strategyGPanel .sg-hold{background:#163c29;color:#86efac;border-color:#2b6342}\n#strategyGPanel .sg-sell{background:#482228;color:#ff9e9e;border-color:#88404b}\n#strategyGPanel .sg-buy{background:#193b60;color:#9bcaff;border-color:#315c8a}\n#strategyGPanel .sg-muted{background:#273344;color:#b4c0d0;border-color:#3a485c}\n#strategyGPanel .sg-action{width:100%;padding:8px 4px;font-weight:700;background:#ffffff0b;border:1px solid #44546a;border-radius:7px;color:#dce7f5;min-height:33px;box-sizing:border-box;white-space:normal;overflow-wrap:anywhere}\n#strategyGPanel .sg-action:hover:not(:disabled){background:#ffffff17;border-color:#7695b9}\n#strategyGPanel .sg-action:disabled{opacity:.45;cursor:not-allowed}\n#strategyGPanel .sg-note{font-size:10px;color:#9eabbc;margin-top:9px;line-height:1.45}\n#strategyGPanel .sg-warning{color:#f5ce71;background:#6d501b30;border:1px solid #80642b;border-radius:6px;padding:7px;margin-bottom:9px}\n#strategyGPanel .sg-status+div{font-size:10px;min-height:2.7em}\n@media(max-width:660px){#strategyGPanel{padding:8px}#strategyGPanel .sg-head{gap:4px 8px;margin-bottom:8px}#strategyGPanel .sg-head h2{font-size:12px}#strategyGPanel .sg-head .sg-meta{font-size:9px}#strategyGPanel .sg-grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}#strategyGPanel .sg-card{padding:7px 5px;gap:5px;border-radius:8px}#strategyGPanel .sg-name{font-size:clamp(10px,3vw,15px)}#strategyGPanel .sg-top>.sg-meta{font-size:9px;padding:2px 4px}#strategyGPanel .sg-meta{font-size:9px}#strategyGPanel .sg-price{grid-template-columns:1fr;gap:5px;padding:5px 0}#strategyGPanel .sg-price>span{font-size:10px;gap:1px}#strategyGPanel .sg-price .sg-meta{font-size:9px}#strategyGPanel .sg-status{font-size:10px;padding:6px 2px;overflow-wrap:anywhere;letter-spacing:.03em}#strategyGPanel .sg-status+div{font-size:9px}#strategyGPanel .sg-action{font-size:9px;padding:5px 2px;min-width:0;min-height:30px}#strategyGPanel .sg-note{font-size:9px}}\n/* Frosted glass only; original layout and trade controls remain unchanged. */\n#strategyGPanel{background:radial-gradient(ellipse at 12% 0%,#35557740,transparent 65%),radial-gradient(ellipse at 95% 100%,#476b9030,transparent 65%),linear-gradient(145deg,#24364b88,#111b2bd9);border-color:#c2ddff30;backdrop-filter:blur(18px) saturate(150%);-webkit-backdrop-filter:blur(18px) saturate(150%);box-shadow:0 8px 28px #0003,inset 0 1px 0 #ffffff18}\n#strategyGPanel .sg-card{background:linear-gradient(150deg,#dbeaff19,#a8c6ee08 70%),#15223555;border-color:#d5e5ff28;backdrop-filter:blur(14px) saturate(145%);-webkit-backdrop-filter:blur(14px) saturate(145%);box-shadow:0 5px 16px #0002,inset 0 1px 0 #ffffff16}\n#strategyGPanel .sg-top>.sg-meta{background:#c0d9ff13;border-color:#d5e5ff25}\n#strategyGPanel .sg-action{background:#dbeaff0d;border-color:#dbeaff2b}\n#strategyGPanel .sg-action:hover:not(:disabled){background:#dbeaff1c}\n\n#strategyGPanel .sg-clickable{cursor:pointer}#strategyGPanel .sg-name.sg-link{color:inherit;text-decoration:none}#strategyGPanel .sg-name.sg-link:hover{text-decoration:underline;text-underline-offset:3px}#strategyGPanel .sg-link:focus-visible{outline:2px solid #91caff;outline-offset:3px;border-radius:3px}#strategyGPanel .sg-navhint{font-size:10px;color:#a9c7e8}#stockBody tr.sg-selected-peer>td{background:#1e426140;box-shadow:inset 0 1px #78b7f36b,inset 0 -1px #78b7f36b}#stockBody tr.sg-selected-peer>td:first-child{box-shadow:inset 3px 0 #78b7f3,inset 0 1px #78b7f36b,inset 0 -1px #78b7f36b}\n #strategyGPanel .sg-price .sg-change{font-size:14px;font-weight:750;font-variant-numeric:tabular-nums;line-height:1.25;white-space:normal}#strategyGPanel .sg-price .sg-change-up{color:#86efac}#strategyGPanel .sg-price .sg-change-down{color:#ff9e9e}#strategyGPanel .sg-price .sg-change-flat{color:#a6b3c5}@media(max-width:660px){#strategyGPanel .sg-price .sg-change{font-size:10px}}";
    style.textContent+="\n#strategyGPanel .sg-risk{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px;padding:9px 11px;margin:0 0 12px;border:1px solid #4d6279;border-radius:8px;background:#1d3048;font-size:12px}#strategyGPanel .sg-risk small{flex-basis:100%}#strategyGPanel .sg-risk button{width:auto}";
    style.textContent+="\n#strategyGPanel .sg-why{border:1px solid #ffffff20;border-radius:7px;padding:7px 8px;font-size:11px;background:#111b2b44;line-height:1.45}#strategyGPanel .sg-why summary{cursor:pointer;color:#b5d6fc;font-weight:750;list-style-position:inside}#strategyGPanel .sg-why dl{margin:8px 0;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.25fr);gap:5px 8px}#strategyGPanel .sg-why dt{color:#a6b3c5}#strategyGPanel .sg-why dd{margin:0;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}#strategyGPanel .sg-why ul{padding-left:17px;margin:5px 0 7px}#strategyGPanel .sg-method{margin:10px 0 0}#strategyGPanel .sg-warn-text{color:#f5ce71}#strategyGPanel .sg-why .sg-score-row{display:grid;grid-template-columns:1fr auto;gap:5px;align-items:center;margin:4px 0}#strategyGPanel .sg-why .sg-score-track{grid-column:1/-1;height:4px;background:#ffffff14;border-radius:4px;overflow:hidden}#strategyGPanel .sg-why .sg-score-fill{height:100%;background:#80b4ed} @media(max-width:660px){#strategyGPanel .sg-why{font-size:9px;padding:5px}#strategyGPanel .sg-why dl{grid-template-columns:1fr;gap:2px}#strategyGPanel .sg-why dd{margin-bottom:4px}}";
    style.textContent+=`
#strategyGPanel .sg-top,body[data-strategy-g-focus="true"] #strategyGPanel .sg-top{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:2px 7px}
#strategyGPanel .sg-top>.sg-name{grid-row:1/3;min-width:0;overflow-wrap:anywhere}
#strategyGPanel .sg-top>.sg-live-return{grid-column:2;justify-self:end;font-size:clamp(22px,2.2vw,30px);font-weight:800;line-height:1.1;font-variant-numeric:tabular-nums;white-space:nowrap}
#strategyGPanel .sg-top>.sg-meta{grid-column:2;justify-self:end}
#strategyGPanel .sg-basket{margin-left:auto;text-align:right;display:grid;gap:2px;min-width:115px}
#strategyGPanel .sg-basket-value{font-size:clamp(24px,2.5vw,34px);line-height:1.1;font-weight:800;font-variant-numeric:tabular-nums}
#strategyGPanel :is(.sg-live-return,.sg-basket-value)[data-tone="up"]{color:#12834d}
#strategyGPanel :is(.sg-live-return,.sg-basket-value)[data-tone="down"]{color:#c43b47}
#strategyGPanel :is(.sg-live-return,.sg-basket-value)[data-tone="flat"]{color:var(--muted,#8b97a8)}
@media(max-width:900px){
body[data-tm-page=home] #strategyGPanel .sg-head{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,auto);align-items:center;column-gap:8px}
body[data-tm-page=home] #strategyGPanel .sg-head>.sg-gems-heading{grid-column:1;grid-row:1;min-width:0}
body[data-tm-page=home] #strategyGPanel .sg-head>.sg-basket{grid-column:2;grid-row:1;margin:0;min-width:0;max-width:48vw;gap:1px}
body[data-tm-page=home] #strategyGPanel .sg-head>.sg-basket .sg-basket-value{font-size:clamp(22px,6vw,30px)}
body[data-tm-page=home] #strategyGPanel .sg-head>.sg-basket .sg-meta{font-size:10px;line-height:1.2;overflow-wrap:anywhere}
body[data-tm-page=home] #strategyGPanel .sg-head>.sg-meta{justify-self:start;margin-left:0}
body[data-tm-page=home] #strategyGPanel .sg-head>.sg-action{grid-column:1/-1}
}
#strategyGPanel .sg-mobile-cmp{display:none}
@media(max-width:900px){
body[data-tm-page=home] #tmNav #tmCmp{display:none!important}
body[data-tm-page=home] #strategyGPanel .sg-normal-size{display:none}
body[data-tm-page=home] #strategyGPanel .sg-top>.sg-name{grid-column:1;grid-row:1;align-self:end}
body[data-tm-page=home] #strategyGPanel .sg-top>.sg-mobile-cmp{display:block;grid-column:1;grid-row:2;align-self:start;font-size:14px;font-weight:650;color:#526176;font-variant-numeric:tabular-nums;line-height:1.3}
body[data-tm-page=home] #strategyGPanel .sg-top>.sg-live-return{grid-column:2;grid-row:1/3;align-self:center}
body[data-tm-page=home] #strategyGPanel .sg-card[data-sg-mode=held] .sg-top>.sg-meta{display:none}
body[data-tm-page=home] #strategyGPanel .sg-card .fy-card-quote{display:none!important}
body[data-tm-page=home] #strategyGPanel .sg-basket[data-complete=true] .sg-basket-note{display:none}
}
/* Keep the sticky header free of filters/transforms: it contains the viewport-fixed bottom navigation. Glass blur belongs on the nav and cards, not their ancestor. */
@media(max-width:900px){
body[data-tm-page=home]{background:radial-gradient(ellipse at 0 0,#e1eee9 0,transparent 48%),radial-gradient(ellipse at 100% 30%,#f5e6c9 0,transparent 50%),linear-gradient(150deg,#f8faf8,#f0f3f7)!important;background-attachment:fixed!important}
body[data-tm-page=home] #tmNav{margin:5px 0 10px!important;border:1px solid #ffffffb3!important;border-radius:18px!important;background:#ffffffd9!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important;filter:none!important;transform:none!important;will-change:auto!important;box-shadow:0 4px 18px #253b5010!important}
body[data-tm-page=home] #tmNav nav{position:fixed!important;top:auto!important;left:8px;right:8px;bottom:6px;border:1px solid #ffffffb3;border-radius:20px;background:#ffffffd9;backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);box-shadow:0 6px 24px #253b501a}
/* Keep selected tab legible even when mobile browsers retain :hover after tapping. */
body[data-trinity-v2=true][data-tm-page] #tmNav nav button[aria-current],
body[data-trinity-v2=true][data-tm-page] #tmNav nav button[aria-current]:is(:hover,:focus,:active){background:#e3ebe8!important;color:#174c3d!important;border-color:transparent!important;box-shadow:none!important;font-weight:750}
body[data-trinity-v2=true][data-tm-page] #tmNav nav button[aria-current] svg{stroke:currentColor!important;color:inherit!important}
body[data-trinity-v2=true][data-tm-page] #tmNav nav button:not([aria-current]):hover{background:transparent!important;color:#475569!important;border-color:transparent!important}

body[data-tm-page=home] #tmNav~.top-bar .tm-header-card,body[data-tm-page=home] #strategyGPanel .sg-grid .sg-card{background:linear-gradient(145deg,#ffffffd9,#ffffff80)!important;border:1px solid #ffffffcf!important;border-radius:21px!important;box-shadow:0 5px 18px #253b5012,inset 0 1px 0 #fff!important;backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px)}
body[data-tm-page=home] #strategyGPanel .sg-risk{background:#fff7e4b3!important;border-radius:16px!important}
body[data-tm-page=home] #strategyGPanel :is(.sg-why,.sg-mini-chart,.sg-action,.sg-status){border-radius:13px!important}
body[data-tm-page=home] #strategyGPanel .sg-top>.sg-mobile-cmp{display:flex;flex-wrap:wrap;align-items:baseline;gap:3px 7px;font-size:15px;font-weight:700}
body[data-tm-page=home] #strategyGPanel .sg-mobile-cmp .sg-inline-return{font-size:14px;font-weight:800;white-space:nowrap}
body[data-tm-page=home] #strategyGPanel .sg-mobile-cmp .sg-inline-return[data-tone=up]{color:#12834d}
body[data-tm-page=home] #strategyGPanel .sg-mobile-cmp .sg-inline-return[data-tone=down]{color:#c43b47}
body[data-tm-page=home] #strategyGPanel .sg-mobile-cmp .sg-inline-return[data-tone=flat]{color:#65758b}
body[data-tm-page=home] #strategyGPanel .sg-top>.sg-live-return{display:none}
body[data-tm-page=home] #strategyGPanel .sg-top>.sg-mobile-cmp{grid-column:1/-1}
body[data-tm-page=home] #tmNav #tmSite[data-market-pulse=true]{position:relative;background:#dcfce7!important;color:#166534!important;border-radius:99px;box-shadow:0 0 0 1px #16a34a30}
body[data-tm-page=home] #tmNav #tmSite[data-market-pulse=true]::after{content:"";position:absolute;inset:0;border-radius:inherit;border:1px solid #16a34a;pointer-events:none;animation:tm-live-pulse 2s ease-out infinite}
@keyframes tm-live-pulse{0%{opacity:.65;transform:scale(1)}75%,100%{opacity:0;transform:scale(1.19)}}
@media(prefers-reduced-motion:reduce){body[data-tm-page=home] #tmNav #tmSite[data-market-pulse=true]::after{animation:none;opacity:0}}
}
/* Trinity Glass 2.0: compact mobile holdings, real data only. */
#strategyGPanel :is(.sg-hero-summary,.sg-expand-toggle,.sg-risk-toggle,.sg-mini-status){display:none}
@media(max-width:900px){
body[data-tm-page=home]{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;background:radial-gradient(ellipse at 8% 0%,#deebe4 0,transparent 52%),radial-gradient(ellipse at 100% 24%,#edf1f6 0,transparent 60%),#f3f6f4!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head{grid-template-columns:minmax(0,1fr) auto;gap:6px 12px;padding:17px 18px;margin:0 0 8px;border-radius:24px;border:1px solid #ffffffd9;background:linear-gradient(145deg,#e3f0e9d9,#ffffff80);box-shadow:0 5px 20px #253b5010,inset 0 1px 0 #fff;backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px)}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head h2{font:750 22px/1.2 -apple-system,BlinkMacSystemFont,system-ui,sans-serif;letter-spacing:-.75px;color:#24392f}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head>.sg-gems-heading{grid-row:1;grid-column:1/-1}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head>.sg-basket{grid-row:2;grid-column:1/-1;text-align:left;max-width:none;margin:0}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-basket-value{font-size:clamp(34px,9vw,44px);font-weight:760;letter-spacing:-1.5px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-basket>.sg-meta{color:#52685b!important;font-size:10px;letter-spacing:.5px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head>.sg-held-badge{display:none}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head>.sg-hero-summary{display:block;grid-row:3;grid-column:1;font-size:11px;font-weight:650;color:#405a4c}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head>.sg-hero-close{grid-row:3;grid-column:2;color:#53665b!important;background:none!important;border:0!important;box-shadow:none!important;font-size:10px!important;justify-self:end;padding:0!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-risk[data-tone=normal]{padding:7px 11px;margin:0 0 12px;background:#ffffffa8!important;border:1px solid #ffffffc9!important;box-shadow:none;border-radius:16px!important;align-items:center;gap:4px 7px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-risk[data-tone=normal]>strong{font-size:11px;flex:1;color:#315b49}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-risk[data-tone=normal][data-expanded=false]>small{display:none}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-risk[data-tone=normal]>.sg-risk-toggle{display:block;background:transparent!important;border:0!important;color:#315b49!important;font-size:11px;font-weight:650;padding:7px 4px;min-height:34px;width:auto}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-grid:not(.sg-fresh-grid)>.sg-card[data-sg-mode=held]{height:auto!important;min-height:0!important;max-height:none!important;flex-basis:100%!important;width:100%!important;overflow:visible;gap:7px;padding:14px 16px!important;border-radius:22px!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-grid:not(.sg-fresh-grid)>.sg-card[data-sg-mode=held]>.sg-gem-body{overflow:visible!important;min-height:0!important;gap:6px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held][data-expanded=false] .sg-mobile-detail{display:none!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top{grid-template-columns:minmax(0,1fr) auto;gap:5px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-name{grid-column:1;grid-row:1;font-size:21px!important;letter-spacing:-.6px;color:#182d25!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-mobile-cmp{grid-column:2;grid-row:1;justify-content:flex-end;align-self:center;gap:4px 6px;color:#263b32;font-size:15px;line-height:1.3;text-align:right}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-card[data-sg-mode=held] .sg-inline-return{font-size:14px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-sector-name{display:flex;justify-content:space-between;align-items:center;color:#586a61!important;font-size:12px;font-weight:550}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-mini-status{display:inline-block;padding:3px 7px;border-radius:8px;background:#edf0ee;color:#52635a;font-size:10px;font-weight:700}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-card .sg-mini-status.sg-mini-sell{background:#fde7e8;color:#a91d32}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-card .sg-mini-status.sg-mini-hold{background:#e3f3e9;color:#17663f}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card .sg-expand-toggle{display:flex;justify-content:space-between;align-items:center;min-height:40px;padding:9px 0 0;margin:2px 0 0;border:0;border-top:1px solid #dce6e1!important;border-radius:0!important;background:transparent!important;color:#4b6256!important;font-size:12px;font-weight:600;text-align:left;width:100%;box-shadow:none!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-expand-toggle::after{content:"⌄";font-size:19px;line-height:1;transition:transform .16s}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-card[data-expanded=true] .sg-expand-toggle::after{transform:rotate(180deg)}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-recommendation-heading h2{font-size:20px;letter-spacing:-.5px}
body[data-trinity-v2=true][data-tm-page=home] #tmNav nav button{font-size:10px!important;min-width:0;gap:4px}
body[data-trinity-v2=true][data-tm-page=home] #tmNav nav button svg{width:20px;height:20px}
@media(max-width:360px){body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-card[data-sg-mode=held] .sg-top>.sg-mobile-cmp{flex-direction:column;align-items:flex-end;gap:1px}}
@media(prefers-reduced-motion:reduce){body[data-tm-page=home] #strategyGPanel .sg-expand-toggle::after{transition:none}}
}
#strategyGPanel :is(.sg-compact-exposure,.sg-basket-spark,.sg-basket-relative),#tmMidSmall{display:none}
@media(max-width:900px){
body[data-trinity-v2=true][data-tm-page=home] #tmNav~.top-bar:not(.tm-top-editing)>#tmNifty,body[data-trinity-v2=true][data-tm-page=home] #tmNav~.top-bar:not(.tm-top-editing)>#tmMidSmall{display:flex!important;flex:1 1 0!important;width:0!important;max-width:none!important;min-width:0!important;flex-direction:column;justify-content:center;gap:3px}
body[data-trinity-v2=true][data-tm-page=home] #tmMidSmall .tm-header-label{font-size:10px;color:#53675d;font-weight:650}
body[data-trinity-v2=true][data-tm-page=home] #tmMidSmall .tm-mid-price{font-size:17px;font-weight:750;color:#20392d;font-variant-numeric:tabular-nums}
body[data-trinity-v2=true][data-tm-page=home] #tmMidSmall .tm-mid-change{font-size:12px;font-weight:700}
body[data-trinity-v2=true][data-tm-page=home] #tmMidSmall .tm-mid-date{font-size:9px;color:#64748b}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head{padding:12px 14px;gap:3px 8px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head h2{font-size:20px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head>.sg-basket{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,43%);gap:2px 8px;align-items:center}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-basket-label{grid-column:1;grid-row:1}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-compact-exposure{display:block;grid-column:1;grid-row:2;font-size:10px;color:#52685b}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-basket-value{grid-column:1;grid-row:3;font-size:clamp(28px,8vw,37px)}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-basket-spark{display:block;grid-column:2;grid-row:1/4;min-width:0;font-size:10px;color:#52685b}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-basket-spark svg{display:block;width:100%;height:55px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-spark-times{display:flex;justify-content:space-between;font-size:9px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-basket-relative{display:flex;align-items:center;justify-content:space-between;grid-column:1/-1;grid-row:5;gap:6px;margin-top:5px;padding-top:6px;border-top:1px solid #91a39845;font-size:10px;color:#405a4c}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-basket-relative strong{white-space:nowrap;font-size:12px;font-variant-numeric:tabular-nums}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-basket-note{grid-column:1/-1;grid-row:4}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head>.sg-hero-summary{display:none}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head>.sg-hero-close{display:none}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-card[data-sg-mode=held] .sg-expand-toggle{min-height:32px;padding-top:4px}
body[data-trinity-v2=true][data-tm-page=home] :is(#tmMidSmall .tm-mid-change,#strategyGPanel .sg-basket-relative strong)[data-tone=up]{color:#12834d}
body[data-trinity-v2=true][data-tm-page=home] :is(#tmMidSmall .tm-mid-change,#strategyGPanel .sg-basket-relative strong)[data-tone=down]{color:#c43b47}
}
/* Independent mobile grid, bypass stored top-bar width, zoom and order. */
#tmCompactIndices,#tmMarketSession{display:none}
@media(max-width:900px){
body[data-trinity-v2=true][data-tm-page=home] #tmNav~.top-bar:not(.tm-top-editing)>:is([data-tm-top-id=nifty],#tmNifty,#tmMidSmall){display:none!important}
body[data-trinity-v2=true][data-tm-page=home] #tmNav~.top-bar:not(.tm-top-editing)>#tmCompactIndices{display:grid!important;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:8px;width:100%!important;flex:0 0 100%!important;order:-100!important;min-width:0}
body[data-trinity-v2=true][data-tm-page=home] #tmCompactIndices .tm-compact-index{box-sizing:border-box;min-width:0;display:grid;grid-template-columns:minmax(0,1fr);gap:2px;padding:9px 11px;background:linear-gradient(145deg,#ffffffde,#ffffff80);border:1px solid #ffffffcf;border-radius:17px;box-shadow:0 4px 12px #253b5010;backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);color:#20392d}
#tmCompactIndices .tm-index-label{font-size:10px;font-weight:700;white-space:nowrap;color:#53675d}
#tmCompactIndices .tm-index-value{font-size:clamp(16px,4.4vw,20px);font-weight:750;letter-spacing:-.5px;line-height:1.15;font-variant-numeric:tabular-nums}
#tmCompactIndices .tm-index-change{font-size:12px;font-weight:700;line-height:1.2;color:#65758b}
#tmCompactIndices .tm-index-change[data-tone=up],#strategyGPanel .sg-basket-relative strong[data-tone=up]{color:#12834d}
#tmCompactIndices .tm-index-change[data-tone=down],#strategyGPanel .sg-basket-relative strong[data-tone=down]{color:#c43b47}
#tmCompactIndices .tm-index-date{font-size:9px;line-height:1.2;color:#64748b}
body[data-tm-page=home] #tmNav #tmSite{display:none!important}
body[data-tm-page=home] #tmNav #tmMarketSession{display:block!important;border-radius:99px;background:#e7ebe9;color:#52635a;padding:5px 8px;font:700 10px system-ui;white-space:nowrap;position:relative}
body[data-tm-page=home] #tmNav #tmMarketSession[data-state=live]{background:#dcfce7;color:#166534}
body[data-tm-page=home] #tmNav #tmMarketSession[data-state=live]::after{content:"";position:absolute;inset:0;border-radius:inherit;border:1px solid #16a34a;pointer-events:none;animation:tm-live-pulse 2s ease-out infinite}
@media(prefers-reduced-motion:reduce){body[data-tm-page=home] #tmNav #tmMarketSession[data-state=live]::after{animation:none;opacity:0}}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head{padding:10px 12px;gap:2px 6px;margin-bottom:6px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-head h2{font-size:19px;margin:0}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-basket-value{font-size:30px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-basket-spark svg{height:42px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-basket-relative{margin-top:2px;padding-top:4px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-risk[data-tone=normal]{padding:3px 10px;margin:0 0 7px;min-height:0}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-risk[data-tone=normal]>.sg-risk-toggle{min-height:28px;padding:3px 4px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-grid:not(.sg-fresh-grid){gap:7px!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-grid:not(.sg-fresh-grid)>.sg-card[data-sg-mode=held]{padding:9px 12px!important;border-radius:17px!important;gap:3px!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held]>.sg-gem-body{gap:3px!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-name{font-size:19px!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-mobile-cmp{font-size:14px;flex-direction:row;flex-wrap:wrap;gap:3px 5px;align-items:baseline}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-card[data-sg-mode=held] .sg-inline-return{font-size:12px}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-sector-name{font-size:11px;padding-right:31px;position:relative}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-expand-toggle{position:absolute;right:8px;top:30px;bottom:auto;width:30px!important;min-width:30px!important;height:30px;min-height:30px!important;margin:0;padding:0!important;justify-content:center;font-size:0!important;border:0!important;z-index:2}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-expand-toggle::after{font-size:20px}
}
/* Fill the remaining Home viewport with the three real holdings. */
@media(max-width:900px){
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *)>.sg-grid.sg-viewport-fill{display:grid!important;grid-template-columns:minmax(0,1fr)!important;grid-template-rows:repeat(3,minmax(min-content,1fr))!important;min-height:var(--sg-viewport-min,0px)!important;align-items:stretch!important;gap:9px!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *)>.sg-grid.sg-viewport-fill>.sg-card[data-sg-mode=held]{align-self:stretch!important;height:auto!important;min-height:0!important;padding:12px 14px!important;justify-content:center!important;box-sizing:border-box}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *)>.sg-grid.sg-viewport-fill>.sg-card>.sg-gem-body{justify-content:center!important;gap:6px!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *)>.sg-grid.sg-viewport-fill+.sg-recommendation-heading{margin-top:var(--sg-recs-offset,18px)!important}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-card[data-sg-mode=held] .sg-expand-toggle{top:auto;bottom:6px}
}
#strategyGPanel .sg-recommendation-heading{margin:18px 0 9px}
#strategyGPanel .sg-recommendation-heading h2{margin:3px 0 0;font-size:20px}
#strategyGPanel .sg-mini-exit-group{display:none}
@media(max-width:900px){
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-card[data-sg-mode=held] .sg-mini-exit-group{display:inline-flex;align-items:center;justify-content:flex-end;gap:5px;flex-wrap:wrap;min-width:0;text-align:right}
#strategyGPanel .sg-mini-entry-gain{font-size:10px;font-weight:650;white-space:nowrap;color:#64748b;font-variant-numeric:tabular-nums}
#strategyGPanel .sg-mini-entry-gain[data-tone=up]{color:#17663f}
#strategyGPanel .sg-mini-entry-gain[data-tone=down]{color:#a91d32}
body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel .sg-card .sg-mini-status.sg-mini-winner{background:#dceee6;color:#145b3d;white-space:nowrap}
}

#strategyGPanel .sg-fresh-header{display:flex;align-items:center;justify-content:space-between;gap:8px}
#strategyGPanel .sg-fresh-stamp{display:block;margin-top:5px;color:#64748b;font-size:11px;line-height:1.4}
#strategyGPanel .sg-fresh-refresh{flex:none;border:1px solid #d5e3da!important;background:#e5efe8!important;color:#24543e!important;border-radius:12px!important;padding:8px 10px!important;font-size:11px!important;font-weight:700!important}
#strategyGPanel .sg-fresh-refresh:disabled{opacity:.55}
`;
    style.textContent+="\n/* TRINITY_HOME_CARD_POLISH_V1 */\n#strategyGPanel .sg-top>.sg-mini-entry-gain{display:none}\n@media(max-width:900px){\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top{grid-template-columns:minmax(0,1fr) auto;column-gap:8px;row-gap:2px}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-name{grid-column:1;grid-row:1/3;align-self:center}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-mobile-cmp{grid-column:2;grid-row:1;align-self:center;justify-content:flex-end}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-mini-entry-gain{display:block;grid-column:2;grid-row:2;justify-self:end;align-self:start;text-align:right;font-size:11px;line-height:1.3;font-weight:600}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-sector-name{padding-right:0}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-expand-toggle:not(:focus-visible){position:absolute!important;width:1px!important;height:1px!important;min-width:0!important;min-height:0!important;padding:0!important;margin:-1px!important;overflow:hidden!important;clip-path:inset(50%)!important;white-space:nowrap!important;border:0!important}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-expand-toggle::after{content:none!important}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-expand-toggle:focus-visible{position:static!important;width:100%!important;height:auto!important;min-height:28px!important;font-size:11px!important;outline:2px solid #638779}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-mini-status.sg-mini-hold{background:#edf0ee;color:#58655e;border:1px solid #dfe4e0}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-mini-status.sg-mini-winner{background:#dcefe2;color:#226347;border:1px solid #c9e2d0}\n}\n";
    style.textContent+="\n/* TRINITY_HOME_RETURN_LAYOUT_V2 */\n#strategyGPanel .sg-sector-name>.sg-mini-entry-gain{display:none}\n@media(max-width:900px){\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-name{grid-row:1;align-self:start}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-mobile-cmp{flex-direction:column;flex-wrap:nowrap;align-items:flex-end;gap:1px}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-sector-name{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:3px 8px;align-items:center}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-sector-name>.sg-mini-entry-gain{display:block;grid-column:1;grid-row:2;justify-self:start;font-size:11px;line-height:1.3}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-sector-name>.sg-mini-exit-group{grid-column:2;grid-row:1/3;justify-self:end;align-self:end}\n}\n";
    style.textContent+="\n/* TRINITY_HOME_SECTOR_ALIGNMENT */\n#strategyGPanel .sg-top>.sg-sector-inline{display:none}\n@media(max-width:900px){\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top{grid-template-rows:auto auto;row-gap:2px;align-items:start}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-sector-inline{display:block;grid-column:1;grid-row:2;align-self:start;color:#586a61;font-size:11px;font-weight:550;line-height:1.2;min-width:0;overflow-wrap:anywhere}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-top>.sg-mobile-cmp{grid-row:1/3;align-self:start}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-sector-name>.sg-sector-original{display:none}\nbody[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-sector-name>.sg-mini-entry-gain,body[data-trinity-v2=true][data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) .sg-card[data-sg-mode=held] .sg-sector-name>.sg-mini-exit-group{grid-row:1}\n}\n";
    document.head.append(style);
    // Keep fixed above reorderable boxes, never participate in Box Order.
    const host=document.getElementById('sgTradeColumn');
    if(host)host.append(section);else bar.before(section);
    const el=(tag,txt,cls)=>{const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n;};
    const button=(txt,action,disabled=false)=>{const b=el("button",txt,"sg-action");b.type="button";b.disabled=disabled;b.onclick=action;return b;};
    const money=v=>Number.isFinite(v)?v.toFixed(2):"—";
    function whyCard(r,data,usable,independent=false){
      if(window.trinityRecommendationEvidence)return window.trinityRecommendationEvidence.why(r,usable,{personal:true,independent,date:data.date});
      const d=el("details",undefined,"sg-why");
      d.append(el("summary","Why this stock?"));
      const x=explanation(r);
      if(!x){d.append(el("div","Ranking evidence unavailable in this saved feed. Refresh the dashboard; no reasons have been inferred.","sg-meta"));return d;}
      d.append(el("div",x.state+" · rank #"+x.rank+" before slot/sector exclusions","sg-meta"));
      if(!usable)d.append(el("div","Historical preview / saved snapshot · "+(data.date||"—")+" · not verified for trading","sg-warn-text"));
      const dl=el("dl");
      for(const [k,v] of x.lines)dl.append(el("dt",k),el("dd",v));
      d.append(dl,el("strong","Priority "+Number(x.score).toFixed(1)+" / 100"));
      for(const [label,v,max] of x.parts){
        const row=el("div",undefined,"sg-score-row");
        row.append(el("span",label),el("strong",Number.isFinite(v)?(max===null?(v>0?"+":"")+v.toFixed(2):v.toFixed(2)+" / "+max):"—"));
        if(max!==null&&Number.isFinite(v)){
          const track=el("div",undefined,"sg-score-track"),fill=el("div",undefined,"sg-score-fill");
          fill.style.width=Math.max(0,Math.min(100,v/max*100))+"%";track.append(fill);row.append(track);
        }
        d.append(row);
      }
      d.append(el("div","Priority is clamped to 0–100, not a probability of profit. Unavailable factor inputs may receive neutral points.","sg-meta"));
      if(x.blockers.length||x.sectorFailures.length){
        d.append(el("strong","What is not confirmed","sg-warn-text"));
        const ul=el("ul");
        for(const v of [...new Set([...x.sectorFailures,...x.blockers])])ul.append(el("li",String(v)));
        d.append(ul);
      }
      d.append(el("div","Trinity Momentum 2.0 uses the ranked list, not an extra setup trigger, fixed target or scanner stop. Entry is at next session close; exit follows a closing break of the active EMA20/30.","sg-meta"));
      return d;
    }
    function openPeers(r,session){
      try{
        mode="daily";
        populateDates(session);
        // Clear only the peer-table display filters so all eligible peers
        // are visible. Ranking, held positions and global eligibility stay intact.
        for(const [active,id] of [[fbOnly,"fbFilterBtn"],[pbOnly,"pbFilterBtn"],[swOnly,"swFilterBtn"],[tpOnly,"tpFilterBtn"],[r50Only,"r50FilterBtn"],[dbOnly,"dbFilterBtn"]]){
          if(active)document.getElementById(id)?.click();
        }
        const idx=currentSectors.findIndex(sec=>sec.name===r.sector);
        if(idx<0){window.alert("No eligible peer table is available for "+r.sector+" on "+dateSelect.value+". TradingView still opens.");return;}
        sortKey="t0";sortAsc=false;updateSortHeaders();
        const row=sectorList.children[idx];
        if(row)row.click();else renderStocks(currentSectors[idx]);
        for(const tr of stockBody.rows){
          if(tr.cells[1]?.querySelector("strong")?.textContent===r.symbol){
            tr.classList.add("sg-selected-peer");break;
          }
        }
        const target=document.getElementById("stockTitle");
        target?.scrollIntoView({behavior:window.matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"start"});
      }catch(err){console.warn("Strategy G peer navigation unavailable",err);window.alert("Peer table unavailable. TradingView still opens.");}
    }
    const account=window.trinityLedger?.enabled?window.trinityLedger:null;
    let state=empty(),storageError="";
    function load(){
      if(account){
        state=account.data?validate(account.data.strategy):empty();
        storageError=account.error||(!account.data?"Loading private portfolio…":"");
        return;
      }
      try{const raw=localStorage.getItem(KEY);state=raw?validate(JSON.parse(raw)):empty();storageError="";}
      catch(e){storageError="Local holdings could not be read. Confirmations disabled; do not clear browser data.";}
    }
    function save(next){
      if(account)return false;
      try{validate(next);localStorage.setItem(KEY,JSON.stringify(next));state=next;window.dispatchEvent(new Event("ledgerChanged"));return true;}
      catch(e){storageError="Unable to save holdings. Action not recorded.";return false;}
    }
    let lastActualQuotes=null;
    const actualMoney=v=>Number.isFinite(v)?"₹"+v.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2}):"—";
    function saveActualFills(groups,date){
      load();if(storageError)throw Error(storageError);
      if(!validDate(date)||date>todayISO())throw Error("Invalid purchase date.");
      const next=JSON.parse(JSON.stringify(state)),summary=[];
      for(const [symbol,fills] of groups){
        const h=next.slots.find(x=>x?.symbol===symbol);
        if(!h)throw Error(symbol+" is not a confirmed holding.");
        if(h.sellSignal)throw Error(symbol+" has a recorded exit signal; review it before editing.");
        if(h.signalDate&&date<=h.signalDate)throw Error("Purchase date cannot precede the recorded signal date for "+symbol);
        const t=fillTotals(fills);h.actualFills=fills;h.bought=date;
        summary.push(symbol+" · "+t.quantity+" shares · avg "+actualMoney(t.average).replace("₹","")+" · cost "+actualMoney(t.cost));
      }
      if(!confirm("Save actual executions on "+date+"?\n"+summary.join("\n")+"\nExisting capital, valuation and cash flows are unchanged."))return;
      if(!save(next))throw Error(storageError||"Save failed.");return true;

    }
    function editActualFills(){
      load();if(storageError)return;
      const holdings=state.slots.filter(Boolean);
      if(!holdings.length){alert("Confirm the actual holdings first.");return;}
      const existing=holdings.flatMap(h=>(Array.isArray(h.actualFills)?h.actualFills:[]).map(f=>h.symbol+","+f.quantity+","+(f.pricePaise/100).toFixed(2))).join("; ");
      const raw=prompt("Record or replace actual fills for existing holdings. Format: SYMBOL,quantity,price; SYMBOL,quantity,price. All fills for each included stock are replaced. Charges excluded.",existing);
      if(raw===null)return;
      try{
        const groups=parseFills(raw);
        const date=prompt("Actual purchase date for these executions (YYYY-MM-DD)",todayISO());
        if(date===null)return;
        if(saveActualFills(groups,date))draw();
      }catch(e){alert(e.message);}
    }
    function importActualFills(){
      const prefix="#trinity-fills=";
      if(!location.hash.startsWith(prefix))return;
      const fragment=location.hash.slice(prefix.length);
      // Never send execution details to the quote server or leave them in the visible URL.
      history.replaceState(history.state,"",location.pathname+location.search);
      try{
        if(location.origin!=="http://127.0.0.1:8765")throw Error("Open the private local dashboard to import executions.");
        if(fragment.length>12000)throw Error("Execution import too large.");
        const raw=decodeURIComponent(fragment),sep=raw.indexOf("~");
        if(sep<0)throw Error("Invalid execution import.");
        if(saveActualFills(parseFills(raw.slice(sep+1)),raw.slice(0,sep)))draw();
      }catch(e){alert("Actual execution import failed: "+e.message);}
    }
    let privateImportStatus="";
    async function importPrivateFile(){
      if(location.origin!=="http://127.0.0.1:8765")return;
      try{
        const response=await fetch("/api/private-fills",{cache:"no-store",headers:{"X-Trinity-Import":"local-fills-v1"}});
        if(!response.ok)throw Error("Local import service HTTP "+response.status);
        const {payload}=await response.json();if(!payload)return;
        load();if(storageError)throw Error(storageError);
        const next=applyPrivateFills(state,payload,todayISO());
        if(next&&!save(next))throw Error(storageError||"Save failed");
        privateImportStatus="Actual executions imported and saved.";
        draw();
      }catch(e){privateImportStatus="Private execution import: "+e.message;draw();}
    }
    function updateActualQuotes(){
      const q=lastActualQuotes||{},now=Date.now(),holdings=state.slots.filter(Boolean);
      const marks=[];
      for(const h of holdings){
        const t=fillTotals(h.actualFills),n=section.querySelector('[data-actual-symbol="'+h.symbol+'"]');
        if(!t)continue;
        const x=q.quotes?.[h.symbol],age=x?(now-Date.parse(x.quoteAt))/1000:Infinity;
        const ok=q.enabled&&Number.isFinite(x?.price)&&x.price>0&&age>=-60&&age<=(q.marketOpen?180:7*86400);
        if(n)n.textContent=ok?(q.marketOpen?"Indicative gross P&L ":"Last quote gross P&L ")+actualMoney(x.price*t.quantity-t.cost)+" ("+((x.price/t.average-1)*100).toFixed(2)+"%)":"Gross P&L — awaiting quote";
        if(ok)marks.push(x.price*t.quantity-t.cost);
      }
      const agg=section.querySelector("#sgActualTotal"),totals=holdings.map(h=>fillTotals(h.actualFills));
      if(agg&&holdings.length&&totals.every(Boolean)){
        const cost=totals.reduce((a,t)=>a+t.cost,0);
        agg.textContent="Actual stock cost "+actualMoney(cost)+" · "+(marks.length===holdings.length?(q.marketOpen?"Indicative gross P&L ":"Last quote gross P&L ")+actualMoney(marks.reduce((a,v)=>a+v,0)):"Gross P&L awaiting all quotes")+" · excludes charges, cash and liabilities";
      }
    }
    document.addEventListener("sectorrs:live-quotes",e=>{lastActualQuotes=e.detail;updateActualQuotes();});
    const expandedGems=new Set();
    let riskExpanded=false;
    const compactHome=()=>window.matchMedia("(max-width:900px)").matches&&document.body.dataset.tmPage==="home"&&!section.closest(".sg-edit-layout");
    // Fill the actual usable mobile viewport, excluding the fixed navigation.
    let fitFrame=0;
    function fitHome(){
      if(fitFrame)return;
      fitFrame=requestAnimationFrame(()=>{
        fitFrame=0;
        const grid=section.querySelector(":scope > .sg-grid:not(.sg-fresh-grid)");
        if(!grid)return;
        const nav=document.querySelector("#tmNav nav"),cards=[...grid.children].filter(n=>n.dataset.sgMode==="held");
        const active=compactHome()&&cards.length===3&&cards.every(c=>c.dataset.expanded!=="true")&&nav&&nav.getBoundingClientRect().height>0;
        grid.classList.toggle("sg-viewport-fill",!!active);
        if(!active){grid.style.removeProperty("--sg-viewport-min");section.style.removeProperty("--sg-recs-offset");return;}
        const v=window.visualViewport,viewportBottom=(v?.offsetTop||0)+(v?.height||window.innerHeight);
        const navTop=Math.min(viewportBottom,nav.getBoundingClientRect().top);
        const gridTop=grid.getBoundingClientRect().top+window.scrollY;
        const h=Math.max(0,Math.floor(navTop-gridTop-8));
        const offset=Math.max(12,Math.ceil(viewportBottom-navTop+12));
        if(grid.style.getPropertyValue("--sg-viewport-min")!==h+"px")grid.style.setProperty("--sg-viewport-min",h+"px");
        if(section.style.getPropertyValue("--sg-recs-offset")!==offset+"px")section.style.setProperty("--sg-recs-offset",offset+"px");
      });
    }
    window.addEventListener("resize",fitHome);
    window.visualViewport?.addEventListener("resize",fitHome);
    window.addEventListener("hashchange",fitHome);
    document.addEventListener("sectorrs:live-quotes",fitHome);
    if(typeof ResizeObserver!=="undefined"){const observer=new ResizeObserver(fitHome);observer.observe(section);observer.observe(bar);}
    let freshRefreshBusy=false,freshRefreshNote="";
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
    function draw(){
      const data=window.STRATEGY_G_PANEL_DATA||{};
      const update=window.DASHBOARD_UPDATE_STATUS;
      const aligned=!update?.target||update.target===data.date;
      const sessions=data.sessions?.length?data.sessions:(window.RS_DATA?.daily_dates||[]).map(d=>d[0]);
      const risk=riskFor(state,sessions,data.date);
      const verified=data.version===1&&data.verified===true;
      const preview=data.version===1&&data.preview===true&&!verified;
      const usable=verified&&data.strategy==="trinity-v2-rs40-ema30-075"&&!data.adjustedSymbols?.some(s=>!data.quarantinedSymbols?.includes(s))&&!data.retained&&!data.prelaunch&&aligned&&(!update||update.state==="CURRENT");
      section.replaceChildren();
      const head=el("div",undefined,"sg-head");
      const heading=el("div",undefined,"sg-gems-heading");
      heading.append(el("span","TRINITY MOMENTUM 2.0 · TOP 3","sg-eyebrow"),el("h2","Three Gems"));
      head.append(heading);
      const count=state.slots.filter(Boolean).length;
      const heldBadge=el("span",count+"/3 held · 5 losses / 10 sessions","sg-meta sg-held-badge");
      const closeBadge=el("span","Close: "+(verified?data.date:preview?data.date+" (preview)":"Unavailable"),"sg-meta sg-hero-close");
      head.append(heldBadge,closeBadge,el("span",count+" holdings · "+(!usable||!risk.known?"Sizing pending":risk.remaining>0?"Reduced exposure":"Normal exposure"),"sg-hero-summary"));
      if(count&&!account)head.append(button("Record actual fills",editActualFills,!!storageError));
      const basket=el("div",undefined,"sg-basket");
      basket.dataset.mode=count?"held":"candidate";
      basket.dataset.ready=String(!storageError&&usable);
      basket.append(el("small",count?"BASKET TODAY":"RECOMMENDATIONS TODAY","sg-meta sg-basket-label"),el("strong","—","sg-basket-value"),el("small","Waiting for quotes","sg-basket-note sg-meta"));
      basket.append(el("small","("+(!usable||!risk.known?"Exposure pending":risk.remaining>0?"Half Exposure":"Normal Exposure")+")","sg-compact-exposure"),el("button",undefined,"sg-basket-spark"),el("div",undefined,"sg-basket-relative"));
      head.append(basket);
      section.append(head);
      if(privateImportStatus)section.append(el("div",privateImportStatus,"sg-meta"));
      if(state.slots.some(h=>h&&fillTotals(h.actualFills))){const t=el("div","Actual stock cost · awaiting complete fills","sg-note");t.id="sgActualTotal";section.append(t);}
      const riskbox=el("div",undefined,"sg-risk");
      riskbox.dataset.tone=!usable||!risk.known?"warning":risk.remaining>0?"reduced":"normal";
      const riskText=(!usable?"PREVIEW ONLY · ":"")+(!risk.known?"SIZING UNKNOWN · "+risk.reason:
        (risk.remaining>0?"HALF SIZE · 16.67% / new stock · "+risk.remaining+" signal sessions remaining (including "+data.date+")":"NORMAL SIZE · 33.33% / new stock")+" · Loss streak "+risk.streak+"/5"+(risk.trigger?" · Last trigger "+risk.trigger:""));
      const riskLabel=el("strong");
      const normalSize=" · 33.33% / new stock";
      if(riskText.includes(normalSize)){
        const [before,after]=riskText.split(normalSize);
        riskLabel.append(document.createTextNode(before),el("span",normalSize,"sg-normal-size"),document.createTextNode(after));
      }else riskLabel.textContent=riskText;
      riskbox.append(riskLabel,el("small",(usable&&risk.known&&risk.remaining===0?"Normal size · 33.33% / new stock. ":"")+"Existing holdings follow the active EMA20/30 exit. Sizing is based on confirmed net P&L, at completed-session close.","sg-meta"));
      if(!state.riskBase&&state.sold.length){
        riskbox.append(button("Initialize actual loss history",()=>{
          load();if(storageError)return;
          const v=window.prompt("Actual current consecutive net losing trades since last reset (0–4). Older recorded sales have no P&L; use your trade history.","0");
          if(v===null)return;
          if(!/^[0-4]$/.test(v.trim())){window.alert("Enter 0 to 4.");return;}
          const t=window.prompt("If a five-loss reduction has already triggered, enter its last trigger trading date YYYY-MM-DD; otherwise leave blank.","");
          if(t===null)return;
          const trigger=t.trim()||null;
          if(trigger&&(!validDate(trigger)||!sessions.includes(trigger)||trigger>data.date)){window.alert("Trigger must be a verified calendar date no later than the feed close.");return;}
          if(!window.confirm("Start sizing history from these confirmed values? Old holdings and sale records are preserved."))return;
          const next=JSON.parse(JSON.stringify(state));next.riskBase={offset:next.sold.length,streak:Number(v),trigger};
          save(next);draw();
        },!usable||!!storageError));
      }
      const riskToggle=el("button",riskExpanded?"Less":"Sizing details","sg-risk-toggle");riskToggle.type="button";
      riskbox.dataset.expanded=String(riskExpanded);riskToggle.setAttribute("aria-expanded",String(riskExpanded));
      riskToggle.onclick=()=>{riskExpanded=!riskExpanded;riskbox.dataset.expanded=String(riskExpanded);riskToggle.setAttribute("aria-expanded",String(riskExpanded));riskToggle.textContent=riskExpanded?"Less":"Sizing details";};
      const cagr=account?.cagrButton?.();
      if(cagr){
        riskbox.dataset.hasCagr="true";
        if(riskbox.dataset.tone==="normal"){
          const streak=el("span","Loss streak ","sg-streak");
          streak.append(el("b",risk.streak+"/5"));
          riskLabel.replaceChildren(el("span","Normal size","sg-size-state"),el("span",normalSize,"sg-normal-size"),el("span"," · ","sg-size-separator"),streak);
          if(risk.trigger)riskLabel.append(el("span"," · Last trigger "+risk.trigger,"sg-last-trigger"));
        }
        riskLabel.after(cagr);
      }
      riskbox.append(riskToggle);section.append(riskbox);
      if(storageError)section.append(el("div",storageError,"sg-note sg-warning"));
      if(data.prelaunch)section.append(el("div","Pre-launch watchlist · first prospective signal from 14 Dec 2026 or later; no historical portfolio imported.","sg-note sg-warning"));
      if(!usable)section.append(el("div",verified?"Last verified close "+data.date+" · saved recommendations; refresh before acting. "+(data.refreshIssue||update?.message||""):preview?"Previous-session preview · "+data.date+" · NOT verified for trading. "+(data.refreshIssue||"")+"":"Completed-session recommendations unavailable. "+(data.reason||"Run open_dashboard.py to refresh completed sessions."),"sg-note sg-warning"));
      // Persist detected exits as a latch; never silently revert a SELL
      // after a reclaim or revised price history.
      if(usable&&!storageError&&!account){
        const next=JSON.parse(JSON.stringify(state));let changed=false;
        for(const h of next.slots){
          if(h&&!h.sellSignal){const sig=signal(h,data,true);if(sig.label==="SELL"){h.sellSignal=sig.breakDate;h.exitEma=sig.ema;changed=true;}}
        }
        if(changed)save(next);
      }
      const recs=suggestions(state,data);
      const grid=el("div",undefined,"sg-grid");
      const freshGrid=el("div",undefined,"sg-grid sg-fresh-grid");
      const primary=state.slots.map((held,i)=>({held,r:held||recs[i],i,independent:false})).filter(x=>!count||x.held);
      const independent=count?(window.trinityRecommendationEvidence?.chooseFresh(data,update).picks||[]).map(({r})=>({held:null,r,i:recs.findIndex(x=>x?.symbol===r.symbol),independent:true})):[];
      const seen=new Set(independent.map(x=>x.r.symbol));
      // Preserve eligible open-slot purchase controls outside the independent top three.
      const extra=count?recs.flatMap((r,i)=>r&&!seen.has(r.symbol)?[{held:null,r,i,independent:false,extra:true}]:[]):[];
      let freshIndex=0,heldIndex=0;
      for(const item of [...primary,...independent,...extra]){
        const {held,r,i}=item,p=r&&data.prices?.[r.symbol],secondary=item.independent||item.extra;
        const displayIndex=secondary?freshIndex++:heldIndex++;
        const card=el("article",undefined,"sg-card");
        card.dataset.sgMode=held?"held":secondary?"fresh":"candidate";
        card.dataset.sgQuantity=String(held?.quantity||fillTotals(held?.actualFills)?.quantity||"");
        const label=item.extra?"OPEN SLOT":secondary?"WATCH "+String(displayIndex+1).padStart(2,"0"):"GEM "+String(displayIndex+1).padStart(2,"0");
        card.append(el("div",label+" · "+(held?"HELD":!usable?"PREVIEW":r?"CANDIDATE":"CASH"),"sg-gem-label"));
        if(secondary){
          const tag=card.firstElementChild;
          tag.textContent=label;
          tag.append(el("span",!usable?"Saved preview":item.extra?"Open slot candidate":"Independent ranking","fr-source"));
        }
        const top=el("div",undefined,"sg-top");
        if(r){
          const link=el("a",r.symbol,"sg-name sg-link");
          link.href="https://www.tradingview.com/chart/?symbol=NSE:"+encodeURIComponent(r.symbol);
          link.target="_blank";link.rel="noopener noreferrer";
          link.title="Open sector peers here and "+r.symbol+" on TradingView";
          link.onclick=()=>openPeers(r,data.date);
          top.append(link,el("span","CMP —","sg-mobile-cmp"));
          card.classList.add("sg-clickable");
          card.title="Click to open sector peers and TradingView";
          card.addEventListener("click",event=>{
            if(event.defaultPrevented||event.target.closest("button,a,input,select,textarea,label,details,summary"))return;
            if(window.getSelection()?.toString())return;
            if(compactHome()&&held){card.querySelector(".sg-expand-toggle")?.click();return;}
            link.click();
          });
        }else top.append(el("span",verified?"CASH":preview?"WAIT":"UNAVAILABLE","sg-name"));
        if(r){const live=el("strong","—","sg-live-return");live.dataset.tone="flat";live.title="Session price return versus previous verified close";top.append(live);}
        top.append(el("span",held?(Number.isFinite(held.targetWeight)?(100*held.targetWeight).toFixed(2)+"% at signal":"Held"):(risk.known?(100*risk.weight).toFixed(2)+"%":"—"),"sg-meta"));
        card.append(top,el("div",r?.sector||(verified?"No eligible distinct-sector candidate":"Completed-session data missing"),"sg-meta sg-sector-name"));
        if(secondary)top.append(card.lastElementChild);
        if(r){
          card.append(el("div","Sector peers · TradingView ↗","sg-navhint"));
          const prices=el("div",undefined,"sg-price");
          const close=el("span"),ema=el("span");
          const priceText=v=>secondary&&Number.isFinite(v)?"₹"+money(v):money(v);
          close.append(el("small",secondary?"Closing price":"Close","sg-meta"),el("strong",priceText(p?.close)));
          const change=p?.changePct;
          const rounded=Number.isFinite(change)?Math.round(change*100)/100:null;
          const tone=rounded>0?"up":rounded<0?"down":"flat";
          const changeLabel=rounded===null?"1D unavailable":(rounded>0?"+":"")+rounded.toFixed(2)+"% · 1D";
          const changeEl=el("small",changeLabel,"sg-change sg-change-"+tone);
          changeEl.title="Latest completed session ("+(data.date||"unavailable")+") versus preceding session close; adjusted daily prices, not live intraday change.";
          close.append(changeEl);
          const active=held?signal(held,data,usable).ema:20;const activeValue=active===30?p?.ema30:active===20?p?.ema20:null;ema.append(el("small",active?"Active EMA"+active:"Active EMA · WAIT","sg-meta"),el("strong",priceText(activeValue)));
          if(Number.isFinite(p?.close)&&Number.isFinite(activeValue)&&activeValue>0){
            const distance=100*(p.close/activeValue-1);
            ema.append(el("small",(distance>0?"+":"")+distance.toFixed(2)+"% vs EMA"+active,"sg-change sg-change-"+(distance>0?"up":distance<0?"down":"flat")));
          }
          prices.append(close,ema);
          const mini=el("div","Loading daily chart…","sg-mini-chart");
          mini.title="One calendar month of daily adjusted hollow candles and EMA20 through the Gem's signal date. Missing genuine opens use HLC bars. Not intraday FYERS data.";
          card.append(mini,prices);
          if(typeof priceChart!=="undefined"&&typeof priceChart.mini==="function"&&Number.isFinite(p?.close)&&Number.isFinite(p?.ema20)){
            priceChart.mini(r.symbol,data.date,p).then(html=>{
              if(!mini.isConnected)return;
              if(html){mini.innerHTML=html;mini.classList.add("sg-mini-ready");}
              else mini.textContent="Daily chart unavailable / not aligned";
            }).catch(()=>{if(mini.isConnected)mini.textContent="Local chart cache unavailable";});
          }else mini.textContent="Daily chart unavailable";
        }
        if(held){
          if(account&&held.quantity>0)card.append(el("div",held.quantity.toLocaleString("en-IN")+" shares · Avg incl. charges "+actualMoney(held.basis/100/held.quantity).replace("₹",""),"sg-meta"));
          const actual=fillTotals(held.actualFills);
          if(actual){const box=el("div",undefined,"sg-meta");box.append(el("strong",actual.quantity.toLocaleString("en-IN")+" shares · Avg "+actualMoney(actual.average).replace("₹","")),el("div","Gross purchase cost "+actualMoney(actual.cost)));const pnl=el("div","Gross P&L — awaiting quote");pnl.dataset.actualSymbol=held.symbol;box.append(pnl);card.append(box);}
          const currentRank=(data.ranked||[]).find(x=>x.symbol===held.symbol);
          if(window.trinityRecommendationEvidence)card.append(window.trinityRecommendationEvidence.why(currentRank,usable,{held:true,personal:true,symbol:held.symbol,date:data.date}));
          else if(currentRank)card.append(whyCard(currentRank,data,usable));
          const sig=signal(held,data,usable);
          // Entry gain is a verified closing-price return, not today's CMP
          // change, actual fill P&L, or the intraday high.
          const entry=Number(sig.entry),last=data.prices?.[held.symbol]?.close;
          const gain=usable&&sig.label!=="WAIT"&&Number.isFinite(entry)&&entry>0&&Number.isFinite(last)&&last>0?100*(last/entry-1):null;
          card.dataset.exitPeriod=sig.label==="HOLD"&&[20,30].includes(sig.ema)?String(sig.ema):"";
          card.dataset.entryCloseGain=Number.isFinite(gain)?String(gain):"";
          card.dataset.exitActivation=sig.activation||"";
          // A previously confirmed exit signal remains visible even if
          // today's feed is stale; label it as a saved signal.
          const display=held.sellSignal&&sig.label==="WAIT"?{label:"SELL",tone:"sell",note:"Saved EMA"+(held.exitEma||" exit")+" break "+held.sellSignal+" · latest unavailable"}:sig;
          card.append(el("div",display.label,"sg-status sg-"+display.tone),
                      el("div",display.note+" · Bought "+held.bought+(Number.isFinite(gain)?" · Verified close since entry "+(gain>0?"+":"")+gain.toFixed(2)+"% ("+data.date+")":""),"sg-meta"));
          card.append(button(display.label==="SELL"?"Sold? · Confirm sale":"Sold manually?",()=>{
            if(account)return account.trade("sell",held);
            if(!window.confirm("Have you actually sold "+held.symbol+"? OK = Yes, sold. Cancel = No, keep holding."))return;
            load();if(storageError||state.slots[i]?.symbol!==held.symbol){draw();return;}
            const next=JSON.parse(JSON.stringify(state));
            const date=window.prompt("Actual sale date YYYY-MM-DD for "+held.symbol,todayISO());
            if(date===null)return;
            if(!validDate(date)||date<held.bought||date>todayISO()||(next.sold.length&&date<next.sold[next.sold.length-1].date)){window.alert("Enter the actual sale date in chronological order.");return;}
            const answer=window.prompt("Actual net realized P&L in rupees after all costs (negative for loss; zero for break-even). Example: -500","");
            if(answer===null)return;
            if(!answer.trim()||!Number.isFinite(Number(answer))){window.alert("Enter a numeric net P&L.");return;}
            if(!next.riskBase&&next.sold.length===0)next.riskBase={offset:0,streak:0,trigger:null};
            next.sold.push({symbol:held.symbol,date,netPnl:Number(answer)});
            next.slots[i]=null;save(next);draw();
          },!!storageError));
        }else if(r){
          const kind=r.state==="ready"?"Ready":r.state==="emerging"&&r.earlyPlan?"Early plan":r.state==="watch"?"Watch":r.state==="emerging"?"Emerging":"Independent";
          // The shared data-status notice already explains unverified snapshots.
          // Do not repeat PREVIEW / WAIT on each candidate card or imply BUY.
          if(item.independent&&i<0){
            card.dataset.watchOnly="true";
            const owned=state.slots.some(h=>h?.symbol===r.symbol);
            const badge=el("div",undefined,"sg-status sg-muted");
            if(owned){
              badge.classList.add("fr-owned");
              const caption=el("div");
              caption.append(el("strong","Already held"),el("small","In your portfolio"));
              badge.append(caption);
            }
            badge.append(el("span","Watchlist only"));
            card.append(badge);
          }
          else if(usable&&risk.known)card.append(el("div",risk.remaining>0?"BUY / HALF SIZE":"BUY / NOT HELD","sg-status sg-buy"));else if(usable)card.append(el("div","WAIT / SIZING","sg-status sg-muted"));
          const metrics=el("div",undefined,"sg-gem-metrics");
          metrics.append(el("span",kind,"sg-kind sg-kind-"+r.state));
          for(const [label,value,cls] of [["Relative strength",r.rs,"rs"],["Rotation priority",r.priority,"priority"]]){
            const cell=el("div",undefined,"sg-gem-metric sg-metric-"+cls);
            const known=Number.isFinite(value);
            cell.append(el("small",label,"sg-meta"),el("strong",known?value.toFixed(1):"—"));
            if(known){const track=el("div",undefined,"sg-gem-track"),fill=el("span");fill.style.width=Math.max(0,Math.min(100,value))+"%";track.append(fill);cell.append(track);}
            metrics.append(cell);
          }
          card.insertBefore(metrics,card.querySelector(".sg-navhint")||card.querySelector(".sg-price")||card.querySelector(".sg-status")||null);
          if(usable)card.append(el("div",item.independent&&i<0?"Independent ranking · not an available portfolio entry":"Entry: next trading session close · no extra trigger","sg-meta"));
          const reasons=whyCard(r,data,usable,item.independent);
          if(secondary){
            const weight=top.querySelector(":scope > .sg-meta:not(.sg-sector-name)");
            if(weight)reasons.append(el("small","Signal allocation · "+weight.textContent));
          }
          card.append(reasons);
          card.append(button("Bought? · Confirm purchase",()=>{
            if(i<0)return;
            if(account)return account.trade("buy",r,data.date);
            const date=window.prompt("Actual purchase date for "+r.symbol+" (YYYY-MM-DD). Only confirm after purchase.",todayISO());
            if(date===null)return;
            if(!validDate(date)||date>todayISO()||date<=data.date||date<"2026-12-14"){window.alert("Confirm only a real purchase after this verified signal date.");return;}
            load();if(storageError||state.slots[i]||suggestions(state,data)[i]?.symbol!==r.symbol){draw();return;}
            const next=JSON.parse(JSON.stringify(state));
            const currentRisk=riskFor(state,sessions,data.date);
            if(!currentRisk.known){draw();return;}
            next.slots[i]={symbol:r.symbol,sector:r.sector,bought:date,signalDate:data.date,targetWeight:currentRisk.weight};
            save(next);draw();
          },i<0||!usable||!risk.known||!!storageError));
        }else{
          card.append(el("div",usable?"WAIT / CASH":"WAIT / DATA","sg-status sg-muted"),el("div",usable?"Keep this slot empty until a candidate is available.":"Refresh completed-session data before acting.","sg-meta"));
        }
        if(held&&r){
          // Retain the original DOM and controls (including saved desktop sizing).
          // Only mobile presentation changes; WAIT/SELL remains visible even collapsed.
          const symbol=held.symbol,status=card.querySelector(".sg-status");
          const sector=card.querySelector(".sg-sector-name");
          if(sector){const label=sector.textContent;sector.replaceChildren(el("span",label,"sg-sector-original"));top.append(el("span",label,"sg-sector-inline"));}
          for(const child of [...card.children]){
            if(!child.matches(".sg-top,.sg-sector-name,.sg-status"))child.classList.add("sg-mobile-detail");
          }
          const toggle=el("button",undefined,"sg-expand-toggle");toggle.type="button";
          const setExpanded=open=>{
            card.dataset.expanded=String(open);
            toggle.setAttribute("aria-expanded",String(open));
            toggle.textContent=open?"Hide chart & position details":"View chart & position details";
            if(open)expandedGems.add(symbol);else expandedGems.delete(symbol);fitHome();
          };
          toggle.onclick=e=>{e.stopPropagation();setExpanded(card.dataset.expanded!=="true");};
          if(status){
            const active=card.dataset.exitPeriod,gain=card.dataset.entryCloseGain,exit=status.textContent.trim()==="SELL",group=el("span",undefined,"sg-mini-exit-group");
            const mini=el("span",exit?"EXIT LATCHED":active?"EMA"+active:"WAIT","sg-mini-status "+(exit?"sg-mini-sell":active==="30"?"sg-mini-winner":active?"sg-mini-hold":"sg-mini-wait"));
            mini.title=(status.nextElementSibling?.textContent||"")+(active?" · Active closing exit EMA"+active:"");group.append(mini);
            if(gain!==""){
              const v=Number(gain),g=el("span","Since entry "+(v>0?"+":"")+v.toFixed(2)+"%","sg-mini-entry-gain");
              g.dataset.tone=v>0?"up":v<0?"down":"flat";g.title="Verified closing gain since purchase-date reference; not today's return or actual fill P&L";sector?.append(g);
            }
            sector?.append(group);
          }
          if(status)status.classList.add("sg-mobile-detail");
          sector?.after(toggle);setExpanded(expandedGems.has(symbol));
        }
        (secondary?freshGrid:grid).append(card);
      }
      section.append(grid);
      if(count){
        const title=el("div",undefined,"sg-recommendation-heading"),row=el("div",undefined,"sg-fresh-header"),label=el("div");
        label.append(el("span","TODAY'S MARKET WATCHLIST","sg-eyebrow"),el("h2","Fresh Recommendations"));
        const refresh=el("button",freshRefreshBusy?"Refreshing…":"↻ Hard refresh","sg-fresh-refresh");refresh.type="button";
        refresh.title=refresh.getAttribute("aria-label")||refresh.textContent;
        refresh.setAttribute("aria-label",refresh.title);
        refresh.textContent=freshRefreshBusy?"…":"↻";
        refresh.disabled=freshRefreshBusy;refresh.onclick=hardFresh;row.append(label,refresh);title.append(row);
        const stamp=update?.target===data.date?rankTime(update.checkedAt):"";
        const verifiedDate=validDate(data.date)?new Date(data.date+"T00:00:00Z").toLocaleDateString("en-GB",{day:"numeric",month:"short",year:"numeric",timeZone:"UTC"}):"Unavailable";
        const stampLine=el("small",(usable?"✓ Verified ranking · ":"Saved / preview ranking · ")+verifiedDate+(stamp?" · "+(stamp.startsWith(verifiedDate.slice(0,-5)+", ")?stamp.split(", ").at(-1):stamp):""),"sg-fresh-stamp");
        stampLine.title="Market close 15:30 IST"+(stamp?" · Feed checked "+stamp:"");
        title.append(stampLine);
        if(freshRefreshNote){const note=el("small",freshRefreshNote,"sg-fresh-stamp");note.setAttribute("role","status");title.append(note);}
        if(!freshGrid.children.length)title.append(el("small","No qualifying recommendations in this feed.","sg-fresh-stamp"));
        section.append(title,freshGrid);
        if(window.trinityRecommendationEvidence?.historyView)section.append(window.trinityRecommendationEvidence.historyView());
      }
      updateActualQuotes();fitHome();
      document.dispatchEvent(new CustomEvent("sectorrs:strategy-g-rendered",{detail:{holdings:storageError?[]:state.slots.filter(Boolean).map(h=>({symbol:h.symbol,bought:h.bought})),date:data.date,usable:usable&&!storageError}}));
    }
    load();draw();
    // Original private-fill import deliberately disabled on V2.
    if(account)window.addEventListener("ledgerChanged",()=>{load();draw();});
    else window.addEventListener("storage",e=>{if(e.key===KEY){load();draw();}});
  }
  if(typeof module!=="undefined"&&module.exports){module.exports={suggestions,signal,validate,empty,riskFor,explanation,fillTotals,parseFills,applyPrivateFills,dailyMark,basketMark};}
  else {window.trinityGemReturns={dailyMark,basketMark};document.addEventListener("DOMContentLoaded",mount);}
})();
