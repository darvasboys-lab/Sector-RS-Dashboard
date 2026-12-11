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
    grid.append(card);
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
  style.textContent="#trinityFreshRecommendations{padding:14px;margin:0 0 12px;border:1px solid var(--line,#465469);border-radius:12px;background:var(--glass,#17212e);color:var(--ink,#e6edf3)}#trinityFreshRecommendations .fresh-head,#trinityFreshRecommendations .fresh-row,#trinityFreshRecommendations .fresh-foot{display:flex;align-items:center;gap:8px;flex-wrap:wrap;justify-content:space-between}#trinityFreshRecommendations h2{font-size:16px;margin:3px 0}#trinityFreshRecommendations small,#trinityFreshRecommendations .fresh-note{font-size:11px;color:var(--muted,#a6b3c5);overflow-wrap:anywhere}#trinityFreshRecommendations .fresh-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin:10px 0}#trinityFreshRecommendations .fresh-card{border:1px solid var(--line,#465469);border-radius:9px;padding:10px;display:grid;gap:5px;min-width:0}#trinityFreshRecommendations .fresh-row{justify-content:flex-start}#trinityFreshRecommendations a{font-weight:750;color:inherit;overflow-wrap:anywhere}#trinityFreshRecommendations .fresh-price{font-size:16px;font-weight:700;font-variant-numeric:tabular-nums}#trinityFreshRecommendations .fresh-metrics,#trinityFreshRecommendations .fresh-status{font-size:12px;font-weight:600}#trinityFreshRecommendations .fresh-foot small{flex:1 1 220px}#trinityFreshRecommendations button{font-size:11px;cursor:pointer}#trinityFreshRecommendations button:disabled{opacity:.5;cursor:default}@media(max-width:650px){#trinityFreshRecommendations .fresh-grid{grid-template-columns:minmax(0,1fr)}}";
  document.head.append(style);panel.insertAdjacentElement("afterend",host);draw();tick();
  setInterval(()=>{draw();tick();},60000);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden){draw();tick();}});
}
document.addEventListener("sectorrs:strategy-g-rendered",()=>{if(!host)mount();else draw();});
document.addEventListener("DOMContentLoaded",mount);
})();
