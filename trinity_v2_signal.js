/* Same close-only, permanently latched winner extension as V5. */
(function(root){
  const KEY='SectorRS.trinityV2.strategyG.v1';
  const good=x=>Number.isFinite(x)&&x>0;
  function signal(h,data,usable){
    const wait=note=>({label:'WAIT',note,tone:'muted',ema:null});
    if(!usable)return wait('Verified close unavailable');
    if(h.sellSignal)return {label:'SELL',note:'Saved EMA'+(h.exitEma||' exit')+' break '+h.sellSignal,tone:'sell',ema:h.exitEma||null,breakDate:h.sellSignal};
    if(!data.prices?.[h.symbol]?.fresh||data.date<h.bought)return wait('Verified purchase / latest close unavailable');
    if(data.adjustedSymbols?.includes(h.symbol))return wait('Adjusted-price revision detected; review before acting');
    const sessions=(data.sessions||[]).filter(d=>d>=h.bought&&d<=data.date);
    const rows=new Map((data.history?.[h.symbol]||[]).map(r=>[r[0],r]));
    const legacy=data.legacyPurchaseHistory;
    if(h.bought==="2026-12-11"&&legacy?.date===h.bought&&legacy.source==="checksum-verified point-in-time vault"&&sessions[0]==="2026-12-14"){
      const values=legacy.marks?.[h.symbol];
      if(Array.isArray(values)&&values.length===3&&good(values[0])&&good(values[1])&&(values[2]===null||good(values[2]))){sessions.unshift(h.bought);rows.set(h.bought,[h.bought,...values]);}
    }
    if(!sessions.length||sessions[0]!==h.bought||sessions.at(-1)!==data.date)return wait('Verified purchase-date history unavailable');
    let entry=null,ema=20,activation=null;
    for(const d of sessions){
      const r=rows.get(d),legacyEntry=d===h.bought&&d==="2026-12-11"&&legacy?.date===d&&legacy.source==="checksum-verified point-in-time vault"&&r?.[3]===null;
      if(!r||r.length!==4||!(legacyEntry?good(r[1])&&good(r[2]):r.slice(1).every(good)))return wait('Missing verified history: '+d);
      const [,v,e20,e30]=r;if(entry===null)entry=v;
      if(ema===20&&v>=entry*1.075){ema=30;activation=d;}
      if(v<(ema===30?e30:e20))return {label:'SELL',note:'EMA'+ema+' closing break '+d,tone:'sell',ema,breakDate:d,activation,entry};
    }
    return {label:'HOLD',note:ema===30?'EMA30 active since '+activation:'EMA20 active · switch after +7.5% closing gain',tone:'hold',ema,activation,entry};
  }
  function monitorData(s,data){
    let h;try{h=JSON.parse(root.localStorage.getItem(KEY)||'null')?.slots?.find(x=>x?.symbol===s);}catch(_){return null;}
    if(!h)return {data,period:20};
    const sig=signal(h,data,!!data?.verified&&!data.retained&&!data.prelaunch);
    if(!sig.ema||sig.label!=='HOLD')return null;
    if(sig.ema===20)return {data,period:20};
    const p=data.prices[s];return {period:30,data:{...data,prices:{...data.prices,[s]:{...p,ema20:p.ema30,exitPeriod:30}}}};
  }
  const api={signal,monitorData};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.trinityV2Signal=api;
})(typeof window!=='undefined'?window:globalThis);
