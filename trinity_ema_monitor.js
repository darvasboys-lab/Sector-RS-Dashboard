/* Informational EMA20 proximity only, never a trade signal. */
const trinityEmaMonitor=(()=>{
  const good=v=>Number.isFinite(v)&&v>0;
  const date=v=>new Date(v).toLocaleDateString("en-CA",{timeZone:"Asia/Kolkata"});
  function evaluate(s,q,data,update,opened,now=Date.now()){
    const p=data?.prices?.[s];
    if(!data?.verified||data.retained||!p?.fresh||!good(p.ema20)||(update&&(update.state!=="CURRENT"||(update.target&&update.target!==data.date))))return {tone:"muted",label:"Verified daily EMA20 unavailable"};
    if(!opened)return {tone:"muted",label:"Market closed · monitor paused",ema:p.ema20};
    if(!q||!good(q.price))return {tone:"muted",label:"Waiting for current quote",ema:p.ema20};
    const t=Date.parse(q.quoteAt),age=(now-t)/1000,session=date(now);
    if(!Number.isFinite(t)||age<-60||age>180||date(t)!==session)return {tone:"muted",label:"Delayed / stale quote · no alert",ema:p.ema20};
    if(typeof data.date!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(data.date)||data.date>=session||(Date.parse(session)-Date.parse(data.date))/86400000>7)return {tone:"muted",label:"Daily EMA20 needs refresh",ema:p.ema20};
    const distance=100*(q.price/p.ema20-1);
    const tone=distance<0?"break":distance<=1?"near":distance<=3?"approach":"above";
    const label=tone==="break"?"INTRADAY EMA20 BREAK":tone==="near"?"HIGH ALERT · NEAR EMA20":tone==="approach"?"APPROACHING EMA20":"ABOVE EMA20";
    return {tone,label,ema:p.ema20,distance,session,reference:data.date,t};
  }
  function crossing(previous,current){
    if(!Number.isFinite(current?.distance))return {next:null,alert:false};
    const next={below:current.distance<0,t:current.t,session:current.session,reference:current.reference};
    if(previous&&previous.session===next.session&&previous.reference===next.reference){
      if(next.t<=previous.t)return {next:previous,alert:false};
      return {next,alert:!previous.below&&next.below};
    }
    return {next,alert:false};
  }
  return {evaluate,crossing};
})();
if(typeof module!=="undefined"&&module.exports)module.exports=trinityEmaMonitor;
