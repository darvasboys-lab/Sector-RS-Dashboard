/* Informational EMA20 proximity only, never a trade signal. */
const trinityEmaMonitor=(()=>{
  const good=v=>Number.isFinite(v)&&v>0;
  const ist=new Intl.DateTimeFormat("en-US",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"});
  function date(v){
    const parts=Object.fromEntries(ist.formatToParts(v).map(({type,value})=>[type,value]));
    return [parts.year,parts.month,parts.day].join("-");
  }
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
  // One provisional DAILY observation per session, not a 20-minute EMA.
  // Always recompute from the immutable completed-session anchor.
  function project(s,q,data,update,opened,now=Date.now()){
    const p=data?.prices?.[s],base=p?.ema20;
    if(!data?.verified||data.retained||!p?.fresh||!good(base)||!good(p.close)||(update&&(update.state!=="CURRENT"||(update.target&&update.target!==data.date))))return {label:"Verified daily EMA20 unavailable"};
    if(!q||!good(q.price))return {label:"Waiting for quote",base};
    const t=Date.parse(q.quoteAt),age=(now-t)/1000;
    if(!Number.isFinite(t)||age< -60||age>(opened?180:7*86400))return {label:"Delayed / stale quote",base};
    const session=date(t),today=date(now);
    if(opened&&session!==today)return {label:"Waiting for current-session quote",base};
    if(typeof data.date!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(data.date)||session<data.date||(Date.parse(session)-Date.parse(data.date))/86400000>7)return {label:"Daily EMA20 needs refresh",base};
    if(session===data.date)return {ema:base,base,distance:100*(q.price/base-1),session,reference:data.date,t,confirmed:true,label:"Completed daily EMA20"};
    // When the provider supplies day change, use its implied prior close
    // to detect inconsistent anchors (e.g. missing sessions or adjustments).
    if(Number.isFinite(q.changePct)&&q.changePct> -100){
      const prior=q.price/(1+q.changePct/100);
      if(Math.abs(prior/p.close-1)>.01)return {label:"Quote / daily close mismatch · EMA estimate withheld",base};
    }
    const ema=base+(2/((p.exitPeriod||20)+1))*(q.price-base),distance=100*(q.price/ema-1);
    return {ema,base,distance,session,reference:data.date,t,confirmed:false,label:opened?"Live daily EMA20 · provisional":"Last quote EMA20 · provisional"};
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
  return {evaluate,crossing,project};
})();
if(typeof module!=="undefined"&&module.exports)module.exports=trinityEmaMonitor;
