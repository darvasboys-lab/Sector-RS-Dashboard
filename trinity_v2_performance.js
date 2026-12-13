/* A18.6: current confirmed basket price returns, separate from model NAV. */
(function(){
  "use strict";
  const valid=x=>typeof x==="number"&&Number.isFinite(x);
  const fmt=x=>valid(x)?(x>0?"+":"")+x.toFixed(2)+"%":"—";
  const tone=x=>valid(x)?x>0?"tp-up":x<0?"tp-down":"":"tp-empty";
  function mean(values){
    return values.length>0&&values.every(valid)?values.reduce((a,b)=>a+b,0)/values.length:null;
  }
  function expression(values){
    return values.length&&values.every(valid)?values.map((x,i)=>(i===0?fmt(x):x<0?" − "+Math.abs(x).toFixed(2)+"%":" + "+x.toFixed(2)+"%")).join(""):"—";
  }
  if(typeof module!=="undefined"&&module.exports){module.exports={mean,expression};return;}
  const root=document.getElementById("trinityPerformance");
  if(!root)return;
  const make=(tag,cls,txt)=>{const e=document.createElement(tag);e.className=cls;if(txt!==undefined)e.textContent=txt;return e;};
  const header=make("div","tp-header"),caption=make("span","tp-muted","Waiting for confirmed holdings");
  header.append(make("strong","","My Three Gems · 2.0"),caption);
  const grid=make("div","tp-grid tp-basket-grid"),note=make("div","tp-muted tp-note");
  const periods=[["Live basket move","live"],["1D price move","move"],["1D held","1d"],["3D held","3d"],["1W held","1w"],["1M held","1m"],["6M held","6m"],["Since buy close","buy"]];
  const tiles=new Map();
  for(const [label,key] of periods){
    const e=make("div","tp-tile"),value=make("strong","tp-empty","—"),formula=make("small","tp-formula","—");
    e.append(make("span","tp-muted",label),value,formula);grid.append(e);tiles.set(key,{e,value,formula});
  }
  function show(key,values,holdings){
    const t=tiles.get(key),v=mean(values);
    t.value.textContent=fmt(v);t.value.className=tone(v);
    t.formula.textContent=expression(values);
    t.e.title=valid(v)?holdings.map((h,i)=>h.symbol+" "+fmt(values[i])).join(" · ")+" · Sum ÷ "+values.length:"Not enough verified history since purchase for every current holding";
  }
  let serial=0,currentHoldings=[],lastLive=null;
  function live(){
    const t=tiles.get("live"),hs=currentHoldings,qs=lastLive?.quotes||{};
    const values=hs.map(h=>{const q=qs[h.symbol],age=q?(Date.now()-Date.parse(q.quoteAt))/1000:Infinity;return lastLive?.enabled&&age>=-60&&age<=(lastLive.marketOpen?180:7*86400)&&valid(q?.changePct)?q.changePct:null;});
    show("live",values,hs);
    const complete=hs.length>0&&values.every(valid);
    if(complete){const oldest=Math.min(...hs.map(h=>Date.parse(qs[h.symbol].quoteAt)));const when=new Date(oldest).toLocaleString("en-GB",{timeZone:"Asia/Kolkata",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",hour12:false})+" IST";t.formula.textContent=expression(values)+" · "+when;t.e.title="Equal-weight stock price change vs previous close, not actual portfolio P&L. "+(lastLive.marketOpen?"Indicative intraday":"Last available quotes")+" · oldest "+when;}
    else t.formula.textContent=hs.length?"Awaiting fresh quotes for all holdings":"No confirmed holdings";
  }
  document.addEventListener("sectorrs:live-quotes",e=>{lastLive=e.detail;live();});
  async function update(event){
    const run=++serial,{holdings=[],date,usable}=event.detail||{},panel=window.STRATEGY_G_PANEL_DATA||{};
    caption.textContent=holdings.length?holdings.map(h=>h.symbol).join(" · "):"No confirmed holdings";
    note.textContent=usable&&holdings.length?"As of "+date+" · 1D price move is market movement, not earned P&L. Held-period returns only after every current holding was purchased. Since buy close is the equal-weight average from each purchase close, before costs; not account P&L or a continuous portfolio record.":"Awaiting verified completed-session data and confirmed holdings";
    currentHoldings=holdings;for(const [,key] of periods)show(key,[],holdings);live();
    if(!usable||!holdings.length||panel.date!==date)return;
    show("move",holdings.map(h=>panel.prices?.[h.symbol]?.fresh?panel.prices[h.symbol].changePct:null),holdings);
    const rows=await Promise.all(holdings.map(async h=>{
      try{return await priceChart.basketReturns(h.symbol,date,panel.prices?.[h.symbol],h.bought);}
      catch(_){return {};}
    }));
    if(run!==serial)return;
    for(const [,key] of periods)if(key!=="move"&&key!=="live")show(key,rows.map(r=>r[key]),holdings);
  }
  const data=window.TRINITY_PERFORMANCE_DATA,m=data?.metrics||{},status=window.DASHBOARD_UPDATE_STATUS;
  const model=make("details","tp-model"),summary=make("summary","tp-model-summary");
  const latest=data?.rows?.at(-1);
  summary.append(make("strong","","V2 forward model · separate portfolio"),make("span","tp-muted","Expand to view theoretical model only"));
  const modelGrid=make("div","tp-grid");
  for(const [label,key] of [["1D","1d"],["3D","3d"],["1W","1w"],["1M","1m"],["6M","6m"],["Since V2 inception","since"],["Incept. CAGR","inceptionCagr"],["2027 YTD","yearReturn"],["2027 CAGR","yearCagr"]]){
    const start=key==="yearCagr"?data?.date?.slice(0,4)+"-01-01":data?.start;
    if(key.endsWith("Cagr")&&!(Date.parse(data?.date)-Date.parse(start)>=90*86400000))continue;
    const tile=make("div","tp-tile");tile.append(make("span","tp-muted",label),make("strong",tone(m[key]),fmt(m[key])));modelGrid.append(tile);
  }
  const stale=!!data&&(!data.complete||(status?.target&&data.date!==status.target)||status?.state&&status.state!=="CURRENT");
  const details=make("div","tp-muted tp-note",(!data?.date?"Awaiting verified inception history":(stale?"Last model mark: ":"As of ")+data.date)+(data?.reason?" · "+data.reason:"")+" · 0.5% round-trip costs · assumed 6% cash yield · CAGR provisional before one year · Not actual account P&L");
  model.append(summary,modelGrid,details);
  root.replaceChildren(header,grid,note,model);
  document.addEventListener("sectorrs:strategy-g-rendered",update);
})();
