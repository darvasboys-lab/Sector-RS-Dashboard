/* Independent fresh-entry watchlist. Read-only; no portfolio, sizing or backtest changes. */
(function(){
"use strict";
function chooseFresh(data, update) {
  const valid = data?.version === 1 && data.verified === true && !data.retained &&
    (!update?.target || update.target === data.date) && (!update || update.state === "CURRENT");
  const picks = [], symbols = new Set(), sectors = new Set();
  if (data?.version === 1 && (data.verified === true || data.preview === true)) {
    for (const r of data.ranked || []) {
      const p = data.prices?.[r.symbol];
      if (!r.symbol || !r.sector || symbols.has(r.symbol) || sectors.has(r.sector) ||
          !(p?.fresh || (data.preview === true && p?.previewAvailable)) ||
          !Number.isFinite(p.close) || p.close <= 0 || !Number.isFinite(p.ema20) || p.ema20 <= 0) continue;
      symbols.add(r.symbol); sectors.add(r.sector); picks.push({r,p});
      if (picks.length === 3) break;
    }
  }
  return {valid,picks};
}
const el=(tag,t,cls)=>{const n=document.createElement(tag);if(t!==undefined)n.textContent=t;if(cls)n.className=cls;return n;};
const money=v=>Number.isFinite(v)?"₹"+v.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2}):"—";
const pct=v=>Number.isFinite(v)?(v>0?"+":"")+v.toFixed(2)+"%":"—";
const fmt=v=>Number.isFinite(v)?v.toFixed(1):"—";
const local=location.origin==="http://127.0.0.1:8765";
let host,quotes={},marketOpen=false,busy=false,error="",key="";
const expanded=new Set();
function whyFacts(r){
  const q=r?.reason||{},parts=q.parts||{},cr=q.cleanRunner||{};
  const n=(v,d=1)=>Number.isFinite(v)?v.toFixed(d):"—";
  const known=(...v)=>v.every(Number.isFinite);
  const state=r?.state==="ready"?"Ready · strict scanner confirmation":r?.state==="emerging"&&r.earlyPlan?"Early plan":r?.state==="watch"?"Watch · strict setup not ready":r?.state==="emerging"?"Emerging · sector not fully confirmed":r?.state==="independent"?"Independent · exceptional stock RS, sector not confirmed":"Not currently ranked";
  const strengths=[];
  if(known(r?.rs))strengths.push("Relative strength "+n(r.rs)+" / 100");
  if(known(q.stock5,q.sector5))strengths.push("5-session stock "+pct(q.stock5)+" vs sector "+pct(q.sector5)+" · edge "+n(q.stock5-q.sector5,2)+" percentage points");
  if(known(q.held20))strengths.push(n(q.held20,0)+"/20 recent closes at or above EMA20");
  if(known(cr.held,cr.days)&&cr.days>0)strengths.push(n(cr.held,0)+"/"+n(cr.days,0)+" historical closes at or above EMA20 ("+n(100*cr.held/cr.days)+"%)");
  if(known(cr.breaks,cr.rate))strengths.push(n(cr.breaks,0)+" historical EMA20 breaks · "+n(cr.rate)+" per 100 eligible transition opportunities");
  if(known(q.offHigh))strengths.push(n(q.offHigh,2)+"% below 52-week high");
  if(Array.isArray(q.tags)&&q.tags.length)strengths.push("Scanner tags: "+q.tags.join(" · "));
  const components=[["Sector & peers",parts.peers,25],["Relative strength",parts.rs,40],["EMA20 persistence",parts.respect,20],["Trend stability",parts.stability,15],["Macro adjustment",parts.macro,null]];
  const verified=known(...components.map(x=>x[1]),r?.priority)&&Math.abs(Math.max(0,Math.min(100,components.reduce((a,x)=>a+x[1],0)))-r.priority)<1e-7;
  return {state,strengths,components,verified,lines:[
    ["Overall ranking",Number.isInteger(r?.rank)?"#"+r.rank:"—"],
    ["Rotation priority",n(r?.priority,2)+" / 100"],
    ["Sector confirmation",q.sectorConfirmed===true?"Confirmed":q.sectorConfirmed===false?"Not confirmed":"Unavailable"],
    ["Moving sector peers",known(q.moved,q.peers)&&q.peers>0?q.moved+"/"+q.peers+" ("+n(100*q.moved/q.peers)+"%)":"Unavailable"],
    ["Sector health",n(q.sectorRS)+" RS · "+n(q.health)+"% above EMA20"],
    ["EMA10 / EMA20 respect",n(q.held10,0)+"/20 · "+n(q.held20,0)+"/20"],
    ["Close above EMA10 / EMA20",pct(q.dist10)+" · "+pct(q.distance)],
    ["Monthly / yearly R1",pct(q.vsMonth)+" · "+pct(q.vsYear)],
    ["Historical clean runner / scanner score",n(cr.score)+" · "+n(q.score)],
    ["Scanner setup",q.entryType||"Unavailable"],
    ["Pattern",q.pattern||"None recorded"]
  ],warnings:[...new Set([...(Array.isArray(q.blockers)?q.blockers:[]),...(Array.isArray(q.sectorChecks?.failures)?q.sectorChecks.failures:[])])]};
}
function why(r,valid,opts={}){
  const k=(opts.held?"held:":opts.personal?"personal:":"fresh:")+(opts.symbol||r?.symbol||"");
  const d=el("details",undefined,opts.personal?"sg-why":"fresh-why");d.open=expanded.has(k);
  d.addEventListener("toggle",()=>{if(d.open)expanded.add(k);else expanded.delete(k);});
  d.append(el("summary",opts.held?"Why this holding?":"Why recommended?"));
  d.append(el("small",(opts.held?"Current ranking evidence, not necessarily the original purchase signal. Holdings are retained by active EMA20/30 exit rules, not current rank.":opts.personal?"Ranked candidate for an open portfolio slot.":"Ranked order, one stock per sector; personal holdings not considered.")+(opts.date?" · "+opts.date:"")));
  if(!valid)d.append(el("small","Saved / preview evidence only; not a current signal."));
  if(!r?.reason){d.append(el("small","No detailed ranking evidence available for this stock in the current feed. No reasons inferred."));return d;}
  const f=whyFacts(r);d.append(el("strong",f.state));
  const ul=el("ul");for(const v of f.strengths)ul.append(el("li",v));
  if(f.strengths.length)d.append(el("strong","Selection evidence"),ul);
  const dl=el("dl");for(const [k,v] of f.lines)dl.append(el("dt",k),el("dd",v));d.append(dl);
  d.append(el("strong","Priority calculation · "+fmt(r.priority)+" / 100"));
  for(const [label,v,max] of f.components){
    const row=el("div",undefined,"tm-evidence-score");row.append(el("span",label),el("strong",Number.isFinite(v)?(max===null?pct(v).replace("%",""):v.toFixed(2)+" / "+max):"—"));
    if(max!==null&&Number.isFinite(v)){const meter=el("meter");meter.min=0;meter.max=max;meter.value=Math.max(0,Math.min(max,v));meter.setAttribute("aria-label",label);row.append(meter);}
    d.append(row);
  }
  d.append(el("small",f.verified?"Score sum matches stored priority (before display rounding).":"Score reconciliation unavailable or mismatched; review the feed."));
  if(f.warnings.length){d.append(el("strong","Unconfirmed conditions / risks"));const list=el("ul");for(const v of f.warnings)list.append(el("li",String(v)));d.append(list);}
  d.append(el("small","Ranking is not a probability of profit. Independent candidates may lack sector and entry confirmation. V2: next-session close entry; EMA20 until +7.5% closing gain, then EMA30; exit next session close after active EMA break."));
  return d;
}
window.trinityRecommendationEvidence={why,whyFacts,chooseFresh};
function draw(){
  if(!host)return;
  const data=window.STRATEGY_G_PANEL_DATA, {valid,picks}=chooseFresh(data,window.DASHBOARD_UPDATE_STATUS);
  const nextKey=picks.map(x=>x.r.symbol).join(",");
  if(nextKey!==key){key=nextKey;}
  const header=el("div",undefined,"fresh-head");
  const title=el("div");title.append(el("small","TODAY'S MARKET WATCHLIST"),el("h2","Fresh Recommendations"));
  const refresh=el("button","↻ Quotes");refresh.type="button";refresh.disabled=!local||!picks.length;refresh.onclick=()=>window.trinityLiveQuotes?.refresh();
  header.append(title,refresh);
  const note=el("div",valid?(data.prelaunch?"Pre-launch watchlist · ":"Ranked at verified close ")+data.date+" · Independent of your holdings and P&L.":(data?.date?"Saved / preview ranking · "+data.date+" · not current for action.":"Waiting for a verified ranking."),"fresh-note");
  const grid=el("div",undefined,"fresh-grid");
  const share=[];
  for(const [i,{r,p}] of picks.entries()){
    const card=el("article",undefined,"fresh-card");
    const row=el("div",undefined,"fresh-row");
    const link=el("a",r.symbol);link.href="https://www.tradingview.com/chart/?symbol="+encodeURIComponent("NSE:"+r.symbol);link.target="_blank";link.rel="noopener noreferrer";
    row.append(el("small",String(i+1).padStart(2,"0")),link);
    const q=quotes[r.symbol],age=q?(Date.now()-Date.parse(q.quoteAt))/1000:Infinity;
    const fresh=!!q&&Number.isFinite(q.price)&&q.price>0&&age>=-60&&age<=(marketOpen?1200:7*86400);
    const display=fresh?q.price:p.close;
    const distance=(display/p.ema20-1)*100;
    const projected=trinityEmaMonitor.project(r.symbol,q,data,window.DASHBOARD_UPDATE_STATUS,marketOpen);
    const status=!valid?"Saved / preview only":!fresh?(local?"Live quote unavailable":"Daily-close candidate"):distance<0?"Below last EMA20 · review":marketOpen&&age>180?"Delayed quote · review":marketOpen?"Above last EMA20 · watch":"Last quote · market closed";
    card.append(row,el("small",r.sector),el("div",money(display)+"  "+(fresh?pct(q.changePct):""),"fresh-price"),
      el("small",fresh?(marketOpen&&age>180?"Delayed quote · ":marketOpen?"CMP · ":"Last quote · ")+new Date(q.quoteAt).toLocaleString("en-GB",{timeZone:"Asia/Kolkata",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",hour12:false})+" IST · "+(q.source||""):"Close · "+data.date),
      el("div","RS "+fmt(r.rs)+"  ·  Priority "+fmt(r.priority),"fresh-metrics"),
      el("small","Last close EMA20 "+money(p.ema20)+" · "+pct(distance)),
      el("small",Number.isFinite(projected.ema)?projected.label+" "+money(projected.ema)+" · "+pct(projected.distance):"Live EMA20 · "+projected.label),
      el("div",status,"fresh-status"));
    card.append(why(r,valid,{date:data.date}));grid.append(card);
    share.push(r.symbol+" | "+r.sector+" | RS "+fmt(r.rs)+" | Priority "+fmt(r.priority)+" | Close "+money(p.close));
  }
  if(!picks.length)grid.append(el("div","No qualifying candidates available."));
  const foot=el("div",undefined,"fresh-foot");
  const copy=el("button","Copy watchlist");copy.type="button";copy.disabled=!valid||!picks.length||!navigator.clipboard;
  copy.onclick=async()=>{try{await navigator.clipboard.writeText(["Fresh momentum watchlist · verified close "+data.date,...share,"Research watchlist only; not personalized investment advice."].join("\n"));copy.textContent="Copied";}catch(_){copy.textContent="Copy unavailable";}};
  foot.append(el("small",error||"Rankings update with the completed-session feed; CMP refreshes every 60s on the local quote server. Intraday prices do not re-rank the market. Research only; not personalized advice."),copy);
  host.replaceChildren(header,note,grid,foot);
}
function mount(){
  if(host)return;
  const panel=document.getElementById("strategyGPanel");
  if(!panel)return;
  host=el("section",undefined,"card");host.id="trinityFreshRecommendations";host.setAttribute("aria-label","Independent fresh recommendations");
  const style=el("style");
  style.textContent="#trinityFreshRecommendations{padding:14px;margin:0 0 12px;border:1px solid var(--line,#465469);border-radius:12px;background:var(--glass,#17212e);color:var(--ink,#e6edf3)}#trinityFreshRecommendations .fresh-head,#trinityFreshRecommendations .fresh-row,#trinityFreshRecommendations .fresh-foot{display:flex;align-items:center;gap:8px;flex-wrap:wrap;justify-content:space-between}#trinityFreshRecommendations h2{font-size:16px;margin:3px 0}#trinityFreshRecommendations small,#trinityFreshRecommendations .fresh-note{font-size:11px;color:var(--muted,#a6b3c5);overflow-wrap:anywhere}#trinityFreshRecommendations .fresh-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin:10px 0}#trinityFreshRecommendations .fresh-card{border:1px solid var(--line,#465469);border-radius:9px;padding:10px;display:grid;gap:5px;min-width:0}#trinityFreshRecommendations .fresh-row{justify-content:flex-start}#trinityFreshRecommendations a{font-weight:750;color:inherit;overflow-wrap:anywhere}#trinityFreshRecommendations .fresh-price{font-size:16px;font-weight:700;font-variant-numeric:tabular-nums}#trinityFreshRecommendations .fresh-metrics,#trinityFreshRecommendations .fresh-status{font-size:12px;font-weight:600}#trinityFreshRecommendations .fresh-foot small{flex:1 1 220px}#trinityFreshRecommendations button{font-size:11px;cursor:pointer}#trinityFreshRecommendations .fresh-why{font-size:11px;border-top:1px solid var(--line,#465469);padding-top:6px}#trinityFreshRecommendations .fresh-why summary{cursor:pointer;font-weight:700}#trinityFreshRecommendations .fresh-why[open]{display:grid;gap:5px}#trinityFreshRecommendations .fresh-why dl{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.35fr);gap:4px;margin:4px 0}#trinityFreshRecommendations .fresh-why dt{color:var(--muted,#a6b3c5)}#trinityFreshRecommendations .fresh-why dd{margin:0;overflow-wrap:anywhere}#trinityFreshRecommendations .fresh-why ul{margin:0;padding-left:16px}#trinityFreshRecommendations button:disabled{opacity:.5;cursor:default}@media(max-width:650px){#trinityFreshRecommendations .fresh-grid{grid-template-columns:minmax(0,1fr)}}";
  style.textContent+="\n.tm-evidence-score{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:3px;align-items:center;margin:4px 0}.tm-evidence-score meter{grid-column:1/-1;width:100%;height:9px}";document.head.append(style);panel.insertAdjacentElement("afterend",host);draw();
  document.addEventListener("sectorrs:live-quotes",event=>{const d=event.detail||{};quotes=d.quotes||{};marketOpen=d.marketOpen===true;error=d.error||(!d.enabled?"Quotes paused; showing dated daily close.":"");draw();});
}
document.addEventListener("sectorrs:strategy-g-rendered",()=>{if(!host)mount();else draw();});
document.addEventListener("DOMContentLoaded",mount);
})();
