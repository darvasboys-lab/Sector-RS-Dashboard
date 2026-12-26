/* Independent fresh-entry watchlist. Read-only; no portfolio, sizing or backtest changes. */
(function(){
"use strict";
function chooseFresh(data, update) {
  const valid = data?.version === 1 && data.verified === true && !data.retained && !data.prelaunch && !data.adjustedSymbols?.some(s=>!data.quarantinedSymbols?.includes(s)) && data.strategy==="trinity-v2-rs40-ema30-075" &&
    (!update?.target || update.target === data.date) && (!update || update.state === "CURRENT");
  const picks = [], symbols = new Set(), sectors = new Set();
  if (data?.version === 1 && (data.verified === true || data.preview === true)) {
    for (const r of data.ranked || []) {
      const p = data.prices?.[r.symbol];
      if (!r.symbol || !r.sector || data.adjustedSymbols?.includes(r.symbol) || symbols.has(r.symbol) || sectors.has(r.sector) ||
          !(p?.fresh || (data.preview === true && p?.previewAvailable)) ||
          !Number.isFinite(p.close) || p.close <= 0 || !Number.isFinite(p.ema20) || p.ema20 <= 0) continue;
      symbols.add(r.symbol); sectors.add(r.sector); picks.push({r,p});
      if (picks.length === 3) break;
    }
  }
  return {valid,picks};
}
const el=(tag,t,cls)=>{const n=document.createElement(tag);if(t!==undefined)n.textContent=t;if(cls)n.className=cls;return n;};
const money=v=>Number.isFinite(v)?v.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2}):"—";
const pct=v=>Number.isFinite(v)?(v>0?"+":"")+v.toFixed(2)+"%":"—";
const fmt=v=>Number.isFinite(v)?v.toFixed(1):"—";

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
  const k=(opts.held?"held:":opts.independent?"independent:":opts.personal?"personal:":"fresh:")+(opts.symbol||r?.symbol||"");
  const d=el("details",undefined,opts.personal?"sg-why":"fresh-why");d.open=expanded.has(k);
  d.addEventListener("toggle",()=>{if(d.open)expanded.add(k);else expanded.delete(k);});
  d.append(el("summary",opts.held?"Why this holding?":"Why recommended?"));
  d.append(el("small",(opts.held?"Current ranking evidence, not necessarily the original purchase signal. Holdings are retained by active EMA20/30 exit rules, not current rank.":opts.personal&&!opts.independent?"Ranked candidate for an open portfolio slot.":"Ranked order, one stock per sector; personal holdings not considered.")+(opts.date?" · "+opts.date:"")));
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
// History is fetched once, only after explicit expansion. It never replaces
// the live panel, account holdings, quote subscription or dated market replay.
let historyPromise=null, historyDate="", historyOpen=false;
const historySources={
  archived:"Archived · verified V2 close",
  point_in_time:"Reconstructed · dated NSE eligibility",
  current_universe:"Reconstructed · today's universe (biased)",
  unavailable:"Unavailable"
};
function historyDay(d){return new Date(d+"T00:00:00Z").toLocaleDateString("en-GB",{day:"numeric",month:"short",year:"numeric",timeZone:"UTC"});}
function validateHistory(data){
  if(data?.version!==1||data.strategy!=="trinity-v2-rs40-ema30-075"||!Array.isArray(data.sessions)||!data.rows||data.sessions.length>800)throw Error("Invalid history");
  if(data.sessions.some((d,i)=>!/^\d{4}-\d{2}-\d{2}$/.test(d)||d<data.start||d>data.target||(i&&d<=data.sessions[i-1])||!historySources[data.rows[d]?.source]||!Array.isArray(data.rows[d].picks)||data.rows[d].picks.length>3))throw Error("Invalid history dates");
  return data;
}
function getHistory(){
  if(!historyPromise)historyPromise=fetch("/trinity_recommendation_history.json",{credentials:"same-origin",cache:"no-store"})
    .then(r=>{if(!r.ok)throw Error("History not published");return r.json();}).then(validateHistory)
    .catch(e=>{historyPromise=null;throw e;});
  return historyPromise;
}
function historyView(){
  const details=el("details",undefined,"sg-why tm-recommendation-history");
  details.open=historyOpen;
  const title=el("summary","Recommendation history · 2 years");details.append(title);
  const body=el("div");details.append(body);
  let loaded=false;
  async function load(){
    if(loaded)return;loaded=true;body.replaceChildren(el("small","Loading daily recommendations…"));
    try{
      const data=await getHistory();
      if(!details.isConnected)return;
      body.replaceChildren();
      if(!data.sessions.length){body.append(el("p","No historical sessions published yet."));return;}
      const dates=[...data.sessions].reverse();
      if(!dates.includes(historyDate))historyDate=dates[0];
      const controls=el("div",undefined,"tm-history-controls");
      controls.style.cssText="display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:8px 0";
      const previous=el("button","◀ 1D"),next=el("button","1D ▶"),latest=el("button","Latest");
      for(const b of [previous,next,latest])b.type="button";
      const select=el("select");select.setAttribute("aria-label","Recommendation history date");
      select.style.cssText="min-width:0;max-width:100%;flex:1";
      for(const d of dates){const o=el("option",historyDay(d));o.value=d;select.append(o);}
      select.value=historyDate;controls.append(previous,select,next,latest);
      const result=el("div");result.setAttribute("aria-live","polite");body.append(controls,result);
      const show=()=>{
        historyDate=select.value;
        previous.disabled=select.selectedIndex>=dates.length-1;
        next.disabled=select.selectedIndex===0;latest.disabled=next.disabled;
        const r=data.rows[historyDate];result.replaceChildren();
        result.append(el("strong",historyDay(historyDate)+" · "+historySources[r.source]));
        const note=r.source==="archived"?"Actual sealed V2 ranking from that close.":r.source==="point_in_time"?"Current V2 rules replayed with dated 20-session NSE eligibility; today's price/sector coverage may omit delisted or reclassified stocks.":r.source==="current_universe"?"Current V2 rules using the current eligible universe (survivorship and future-membership bias). This is not an original historical recommendation.":"No reliable scanner data for this session.";
        result.append(el("small",note));
        if(r.eligibilityAsOf)result.append(el("small","Eligibility as of "+r.eligibilityAsOf));
        if(Number.isFinite(r.breadth))result.append(el("small","Market breadth "+r.breadth.toFixed(1)+"%"+(r.regime?" · "+r.regime:"")));
        if(!r.picks.length){result.append(el("p",r.source==="unavailable"?"History unavailable":"No qualifying candidates"));return;}
        for(const [i,p] of r.picks.entries()){
          const card=el("div",undefined,"line");card.style.cssText="display:flex;justify-content:space-between;gap:8px;padding:8px 0;border-bottom:1px solid #64748b33";
          const l=el("div"),v=el("div");v.style.textAlign="right";
          l.append(el("strong",(i+1)+" · "+p.symbol),el("small",p.sector+" · "+(p.state||"Ranked")));
          v.append(el("strong","RS "+fmt(p.rs)+" · Priority "+fmt(p.priority)),el("small","Close ₹"+money(p.close)+" · "+pct(p.changePct)));
          card.append(l,v);result.append(card);
        }
        result.append(el("small","Independent historical watchlist · excludes current holdings, CMP, and trade controls. Not a backtest or a live signal."));
      };
      select.onchange=show;previous.onclick=()=>{if(!previous.disabled){select.selectedIndex++;show();}};
      next.onclick=()=>{if(!next.disabled){select.selectedIndex--;show();}};
      latest.onclick=()=>{select.selectedIndex=0;show();};
      show();
    }catch(e){
      loaded=false;body.replaceChildren(el("small","History cache unavailable. Live recommendations are unaffected."));
      const retry=el("button","Retry");retry.type="button";retry.onclick=load;body.append(retry);
    }
  }
  details.addEventListener("toggle",()=>{if(!details.isConnected)return;historyOpen=details.open;if(details.open)load();});
  if(details.open)queueMicrotask(load);
  return details;
}
window.trinityRecommendationEvidence={why,whyFacts,chooseFresh,historyView,validateHistory};
})();
