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
  const q=r.reason||{}, parts=q.parts||{};
  const state=r.state==="ready"?"Ready · strict scanner confirmation":r.state==="emerging"&&r.earlyPlan?"Early plan":r.state==="watch"?"Watch · strict setup not ready":r.state==="emerging"?"Emerging · sector not fully confirmed":r.state==="independent"?"Independent · exceptional stock RS, sector not confirmed":"Tier unavailable";
  const n=(v,d=1)=>Number.isFinite(v)?v.toFixed(d):"—";
  return {state,lines:[
    ["Overall ranking",Number.isInteger(r.rank)?"#"+r.rank:"—"],
    ["Stock relative strength",n(r.rs)+" / 100"],
    ["Rotation priority",n(r.priority)+" / 100"],
    ["Sector confirmation",q.sectorConfirmed===true?"Confirmed":q.sectorConfirmed===false?"Not fully confirmed":"Unavailable"],
    ["Moving sector peers",Number.isFinite(q.moved)&&Number.isFinite(q.peers)?q.moved+"/"+q.peers+" peers gained ≥3% in 5 sessions and above EMA20":"Unavailable"],
    ["Sector health",n(q.sectorRS)+" RS · "+n(q.health)+"% above EMA20"],
    ["5-session returns","Stock "+pct(q.stock5)+" · sector "+pct(q.sector5)],
    ["EMA20 persistence",n(q.held20,0)+"/20 closes at or above EMA20"],
    ["52-week high distance",n(q.offHigh,2)+"% below high"],
    ["Scanner setup",q.entryType||"Unavailable"],
    ["Priority components","Peers "+n(parts.peers,2)+"/30 · RS "+n(parts.rs,2)+"/25 · EMA20 "+n(parts.respect,2)+"/25 · Stability "+n(parts.stability,2)+"/20 · Macro "+n(parts.macro,2)]
  ],warnings:[...new Set([...(Array.isArray(q.blockers)?q.blockers:[]),...(Array.isArray(q.sectorChecks?.failures)?q.sectorChecks.failures:[])])]};
}
function why(r,valid){
  const d=el("details",undefined,"fresh-why");d.open=expanded.has(r.symbol);
  d.addEventListener("toggle",()=>{if(d.open)expanded.add(r.symbol);else expanded.delete(r.symbol);});
  d.append(el("summary","Why recommended?"));
  const f=whyFacts(r);d.append(el("strong",f.state),el("small","Selected in ranked order, one stock per sector; personal portfolio not considered."));
  if(!valid)d.append(el("small","Saved / preview evidence only."));
  const dl=el("dl");for(const [k,v] of f.lines)dl.append(el("dt",k),el("dd",v));d.append(dl);
  if(!r.reason)d.append(el("small","Detailed ranking inputs unavailable; no additional reasons inferred."));
  if(f.warnings.length){d.append(el("strong","Unconfirmed conditions"));const ul=el("ul");for(const v of f.warnings)ul.append(el("li",String(v)));d.append(ul);}
  d.append(el("small","Ranking scores are not probabilities of profit. A fresh candidate is not a guaranteed return or a personalized buy instruction."));
  return d;
}
function draw(){
  if(!host)return;
  const data=window.STRATEGY_G_PANEL_DATA, {valid,picks}=chooseFresh(data,window.DASHBOARD_UPDATE_STATUS);
  const nextKey=picks.map(x=>x.r.symbol).join(",");
  if(nextKey!==key){key=nextKey;quotes={};}
  const header=el("div",undefined,"fresh-head");
  const title=el("div");title.append(el("small","TODAY'S MARKET WATCHLIST"),el("h2","Fresh Recommendations"));
  const refresh=el("button","↻ Quotes");refresh.type="button";refresh.disabled=!local||busy||!picks.length;refresh.onclick=tick;
  header.append(title,refresh);
  const note=el("div",valid?"Ranked at verified close "+data.date+" · Independent of your holdings and P&L.":(data?.date?"Saved / preview ranking · "+data.date+" · not current for action.":"Waiting for a verified ranking."),"fresh-note");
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
    const status=!valid?"Saved / preview only":!fresh?(local?"Live quote unavailable":"Daily-close candidate"):distance<0?"Below last EMA20 · review":marketOpen&&age>180?"Delayed quote · review":marketOpen?"Above last EMA20 · watch":"Last quote · market closed";
    card.append(row,el("small",r.sector),el("div",money(display)+"  "+(fresh?pct(q.changePct):""),"fresh-price"),
      el("small",fresh?"Quote · "+new Date(q.quoteAt).toLocaleString("en-GB",{timeZone:"Asia/Kolkata",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",hour12:false})+" IST · "+(q.source||""):"Close · "+data.date),
      el("div","RS "+fmt(r.rs)+"  ·  Priority "+fmt(r.priority),"fresh-metrics"),
      el("small","Last close EMA20 "+money(p.ema20)+" · "+pct(distance)),
      el("div",status,"fresh-status"));
    card.append(why(r,valid));grid.append(card);
    share.push(r.symbol+" | "+r.sector+" | RS "+fmt(r.rs)+" | Priority "+fmt(r.priority)+" | Close "+money(p.close));
  }
  if(!picks.length)grid.append(el("div","No qualifying candidates available."));
  const foot=el("div",undefined,"fresh-foot");
  const copy=el("button","Copy watchlist");copy.type="button";copy.disabled=!valid||!picks.length||!navigator.clipboard;
  copy.onclick=async()=>{try{await navigator.clipboard.writeText(["Fresh momentum watchlist · verified close "+data.date,...share,"Research watchlist only; not personalized investment advice."].join("\n"));copy.textContent="Copied";}catch(_){copy.textContent="Copy unavailable";}};
  foot.append(el("small",error||"Rankings update with the completed-session feed; CMP refreshes every 60s on the local quote server. Intraday prices do not re-rank the market. Research only; not personalized advice."),copy);
  host.replaceChildren(header,note,grid,foot);
}
async function tick(){
  if(!local||busy||!host||document.hidden)return;
  const requested=chooseFresh(window.STRATEGY_G_PANEL_DATA,window.DASHBOARD_UPDATE_STATUS).picks.map(x=>x.r.symbol);
  if(!requested.length)return;
  busy=true;
  try{
    const r=await fetch("/api/free-quotes?"+new URLSearchParams({symbols:requested.join(",")}),{cache:"no-store"});
    if(!r.ok)throw Error("HTTP "+r.status);
    const b=await r.json();quotes=b.quotes||{};marketOpen=b.marketOpen===true;error="";
  }catch(_){quotes={};error="Live quote connection unavailable; showing dated daily close.";}
  finally{busy=false;draw();}
}
function mount(){
  if(host)return;
  const panel=document.getElementById("strategyGPanel");
  if(!panel)return;
  host=el("section",undefined,"card");host.id="trinityFreshRecommendations";host.setAttribute("aria-label","Independent fresh recommendations");
  const style=el("style");
  style.textContent="#trinityFreshRecommendations{padding:14px;margin:0 0 12px;border:1px solid var(--line,#465469);border-radius:12px;background:var(--glass,#17212e);color:var(--ink,#e6edf3)}#trinityFreshRecommendations .fresh-head,#trinityFreshRecommendations .fresh-row,#trinityFreshRecommendations .fresh-foot{display:flex;align-items:center;gap:8px;flex-wrap:wrap;justify-content:space-between}#trinityFreshRecommendations h2{font-size:16px;margin:3px 0}#trinityFreshRecommendations small,#trinityFreshRecommendations .fresh-note{font-size:11px;color:var(--muted,#a6b3c5);overflow-wrap:anywhere}#trinityFreshRecommendations .fresh-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin:10px 0}#trinityFreshRecommendations .fresh-card{border:1px solid var(--line,#465469);border-radius:9px;padding:10px;display:grid;gap:5px;min-width:0}#trinityFreshRecommendations .fresh-row{justify-content:flex-start}#trinityFreshRecommendations a{font-weight:750;color:inherit;overflow-wrap:anywhere}#trinityFreshRecommendations .fresh-price{font-size:16px;font-weight:700;font-variant-numeric:tabular-nums}#trinityFreshRecommendations .fresh-metrics,#trinityFreshRecommendations .fresh-status{font-size:12px;font-weight:600}#trinityFreshRecommendations .fresh-foot small{flex:1 1 220px}#trinityFreshRecommendations button{font-size:11px;cursor:pointer}#trinityFreshRecommendations .fresh-why{font-size:11px;border-top:1px solid var(--line,#465469);padding-top:6px}#trinityFreshRecommendations .fresh-why summary{cursor:pointer;font-weight:700}#trinityFreshRecommendations .fresh-why[open]{display:grid;gap:5px}#trinityFreshRecommendations .fresh-why dl{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.35fr);gap:4px;margin:4px 0}#trinityFreshRecommendations .fresh-why dt{color:var(--muted,#a6b3c5)}#trinityFreshRecommendations .fresh-why dd{margin:0;overflow-wrap:anywhere}#trinityFreshRecommendations .fresh-why ul{margin:0;padding-left:16px}#trinityFreshRecommendations button:disabled{opacity:.5;cursor:default}@media(max-width:650px){#trinityFreshRecommendations .fresh-grid{grid-template-columns:minmax(0,1fr)}}";
  document.head.append(style);panel.insertAdjacentElement("afterend",host);draw();tick();
  setInterval(()=>{draw();tick();},60000);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden){draw();tick();}});
}
document.addEventListener("sectorrs:strategy-g-rendered",()=>{if(!host)mount();else draw();});
document.addEventListener("DOMContentLoaded",mount);
})();
