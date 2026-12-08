/* Strategy G: local manual trade tracker. No order execution. */
(function(){
  "use strict";
  const KEY="SectorRS.strategyG.v1";
  const validDate=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x+"T00:00:00Z"))&&new Date(x+"T00:00:00Z").toISOString().slice(0,10)===x;
  const today=()=>new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date()).filter(x=>x.type!=="literal").reduce((o,x)=>(o[x.type]=x.value,o),{});
  function todayISO(){const d=today();return d.year+"-"+d.month+"-"+d.day;}
  const empty=()=>({version:1,slots:[null,null,null],sold:[]});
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
      const r=(data.ranked||[]).find(x=>!symbols.has(x.symbol)&&!sectors.has(x.sector)&&!sold.has(x.symbol)&&data.prices?.[x.symbol]?.fresh);
      if(!r)return null;
      symbols.add(r.symbol);sectors.add(r.sector);return r;
    });
  }
  function signal(held,data,usable){
    const p=data?.prices?.[held.symbol];
    if(!usable||!p?.fresh||data.date<held.bought)return {label:"WAIT",note:"Verified close unavailable",tone:"muted"};
    // A first observed break is not erased by a later reclaim. The
    // backtest exits after the breakdown, not only while below the EMA.
    const broken=(p.lastBreak&&p.lastBreak>=held.bought)||(held.sellSignal&&held.sellSignal>=held.bought);
    if(broken)return {label:"SELL",note:"EMA20 break "+(held.sellSignal||p.lastBreak),tone:"sell"};
    return {label:"HOLD",note:"No EMA20 close break since purchase",tone:"hold"};
  }
  function mount(){
    const bar=document.querySelector(".top-bar");if(!bar)return;
    const section=document.createElement("section");section.id="strategyGPanel";section.className="card";
    const style=document.createElement("style");
    style.textContent="#strategyGPanel{margin:0 0 14px;padding:12px 14px}#strategyGPanel .sg-head{display:flex;align-items:center;gap:9px;flex-wrap:wrap;margin-bottom:8px}#strategyGPanel .sg-head h2{margin:0;font-size:16px}#strategyGPanel .sg-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px}#strategyGPanel .sg-card{background:#0d1117;border:1px solid #30363d;border-radius:8px;padding:12px;min-width:0;display:flex;flex-direction:column;gap:7px}#strategyGPanel .sg-name{font-size:clamp(15px,2vw,21px);font-weight:750;overflow-wrap:anywhere;color:#e6edf3}#strategyGPanel .sg-top,#strategyGPanel .sg-price{display:flex;gap:6px;align-items:baseline;justify-content:space-between;flex-wrap:wrap}#strategyGPanel .sg-meta{color:#8b949e;font-size:11px;overflow-wrap:anywhere}#strategyGPanel .sg-status{text-align:center;border-radius:6px;padding:7px;font-size:15px;font-weight:750;letter-spacing:.04em}#strategyGPanel .sg-hold{background:#123a25;color:#7ee787}#strategyGPanel .sg-sell{background:#461d20;color:#ff8b83}#strategyGPanel .sg-buy{background:#173552;color:#91caff}#strategyGPanel .sg-muted{background:#21262d;color:#a8b3c1}#strategyGPanel .sg-action{width:100%;padding:7px;font-weight:600}#strategyGPanel .sg-note{font-size:11px;color:#8b949e;margin-top:7px;line-height:1.4}#strategyGPanel .sg-warning{color:#eab308}#strategyGPanel .sg-status+div{font-size:11px} @media(max-width:660px){#strategyGPanel{padding:8px}#strategyGPanel .sg-grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:4px}#strategyGPanel .sg-card{padding:6px;gap:5px}#strategyGPanel .sg-name{font-size:clamp(10px,3vw,15px)}#strategyGPanel .sg-meta,#strategyGPanel .sg-price{font-size:10px}#strategyGPanel .sg-status{font-size:11px;padding:5px 2px;overflow-wrap:anywhere}#strategyGPanel .sg-action{font-size:10px;padding:5px 2px;white-space:normal;overflow-wrap:anywhere;min-width:0}#strategyGPanel .sg-top,#strategyGPanel .sg-price{gap:3px}}";
    document.head.append(style);
    // Keep fixed above reorderable boxes, never participate in Box Order.
    bar.before(section);
    const el=(tag,txt,cls)=>{const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n;};
    const button=(txt,action,disabled=false)=>{const b=el("button",txt,"sg-action");b.type="button";b.disabled=disabled;b.onclick=action;return b;};
    const money=v=>Number.isFinite(v)?"₹"+v.toFixed(2):"—";
    let state=empty(),storageError="";
    function load(){
      try{const raw=localStorage.getItem(KEY);state=raw?validate(JSON.parse(raw)):empty();storageError="";}
      catch(e){storageError="Local holdings could not be read. Confirmations disabled; do not clear browser data.";}
    }
    function save(next){
      try{validate(next);localStorage.setItem(KEY,JSON.stringify(next));state=next;return true;}
      catch(e){storageError="Unable to save holdings. Action not recorded.";return false;}
    }
    function draw(){
      const data=window.STRATEGY_G_PANEL_DATA||{};
      const update=window.DASHBOARD_UPDATE_STATUS;
      const aligned=!update?.target||update.target===data.date;
      const usable=data.version===1&&data.verified===true&&aligned&&update?.state!=="STALE";
      section.replaceChildren();
      const head=el("div",undefined,"sg-head");head.append(el("h2","STRATEGY G · TOP 3"));
      const count=state.slots.filter(Boolean).length;
      head.append(el("span",count+"/3 held · 33.33% target each","sg-meta"),el("span","Close: "+(data.date||"Unavailable"),"sg-meta"));
      section.append(head);
      if(storageError)section.append(el("div",storageError,"sg-note sg-warning"));
      if(!usable)section.append(el("div","Saved data only / not verified for current session. "+(data.reason||"Run strategy_g_panel.py and refresh dashboard."),"sg-note sg-warning"));
      // Persist detected exits as a latch; never silently revert a SELL
      // after a reclaim or revised price history.
      if(usable&&!storageError){
        const next=JSON.parse(JSON.stringify(state));let changed=false;
        for(const h of next.slots){
          if(h&&!h.sellSignal&&signal(h,data,true).label==="SELL"){h.sellSignal=data.prices[h.symbol].lastBreak||data.date;changed=true;}
        }
        if(changed)save(next);
      }
      const recs=suggestions(state,data);
      const grid=el("div",undefined,"sg-grid");
      for(let i=0;i<3;i++){
        const held=state.slots[i],r=held||recs[i],p=r&&data.prices?.[r.symbol];
        const card=el("article",undefined,"sg-card");
        const top=el("div",undefined,"sg-top");
        top.append(el("span",r?.symbol||"CASH","sg-name"),el("span","33.33%","sg-meta"));
        card.append(top,el("div",r?.sector||"No eligible distinct-sector candidate","sg-meta"));
        if(r){
          const prices=el("div",undefined,"sg-price");
          prices.append(el("span","Close "+money(p?.close)),el("span","EMA20 "+money(p?.ema20),"sg-meta"));
          card.append(prices);
        }
        if(held){
          const sig=signal(held,data,usable);
          // A previously confirmed exit signal remains visible even if
          // today's feed is stale; label it as a saved signal.
          const display=held.sellSignal&&sig.label==="WAIT"?{label:"SELL",tone:"sell",note:"Saved EMA20 break "+held.sellSignal+" · latest unavailable"}:sig;
          card.append(el("div",display.label,"sg-status sg-"+display.tone),
                      el("div",display.note+" · Bought "+held.bought,"sg-meta"));
          card.append(button(display.label==="SELL"?"Sold? · Confirm sale":"Sold manually?",()=>{
            if(!window.confirm("Have you actually sold "+held.symbol+"? OK = Yes, sold. Cancel = No, keep holding."))return;
            load();if(storageError||state.slots[i]?.symbol!==held.symbol){draw();return;}
            const next=JSON.parse(JSON.stringify(state));
            next.sold.push({symbol:held.symbol,date:todayISO()});
            next.slots[i]=null;save(next);draw();
          },!!storageError));
        }else if(r){
          const kind=r.state==="ready"?"Ready":r.state==="emerging"&&r.earlyPlan?"Early plan":r.state==="watch"?"Watch":r.state==="emerging"?"Emerging":"Independent";
          card.append(el("div",usable?"BUY / NOT HELD":"WAIT","sg-status sg-"+(usable?"buy":"muted")),
                      el("div",kind+" · RS "+Number(r.rs).toFixed(1)+" · priority "+Number(r.priority).toFixed(1),"sg-meta"));
          card.append(button("Bought? · Confirm purchase",()=>{
            const date=window.prompt("Actual purchase date for "+r.symbol+" (YYYY-MM-DD). Only confirm after purchase.",todayISO());
            if(date===null)return;
            if(!validDate(date)||date>todayISO()){window.alert("Enter a valid purchase date, not in the future.");return;}
            load();if(storageError||state.slots[i]||suggestions(state,data)[i]?.symbol!==r.symbol){draw();return;}
            const next=JSON.parse(JSON.stringify(state));
            next.slots[i]={symbol:r.symbol,sector:r.sector,bought:date,signalDate:data.date};
            save(next);draw();
          },!usable||!!storageError));
        }else{
          card.append(el("div","WAIT / CASH","sg-status sg-muted"),el("div","Keep this slot empty until a candidate is available.","sg-meta"));
        }
        grid.append(card);
      }
      section.append(grid,el("div","Original G: one stock per sector · 1/3 target on entry · no breadth gate or profit target · EMA20 daily close exit; backtest executes next close. Latest session only, independent of replay date. Manual confirmations, no broker orders. Holdings saved in this browser.","sg-note"));
    }
    load();draw();
    window.addEventListener("storage",e=>{if(e.key===KEY){load();draw();}});
  }
  if(typeof module!=="undefined"&&module.exports){module.exports={suggestions,signal,validate,empty};}
  else document.addEventListener("DOMContentLoaded",mount);
})();
