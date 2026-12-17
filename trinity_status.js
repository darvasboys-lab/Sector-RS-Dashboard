/* A successful website check and the age of exchange prices are independent. */
(function () {
  "use strict";
  const formatter = new Intl.DateTimeFormat("en-GB", {
    timeZone:"Asia/Kolkata",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"
  });
  const time = ms => Number.isFinite(ms) ? formatter.format(ms)+" IST" : "—";
  const clock = new Intl.DateTimeFormat("en-GB", {
    timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"
  });
  const compactTime = ms => "CMP "+(Number.isFinite(ms)?clock.format(ms):"—");
  function describe(detail, now, last) {
    const {quotes={},requested=[],marketOpen,enabled,error}=detail;
    const stocks=requested.filter(s=>s!=="INDEX:NIFTY50");
    const wanted=stocks.length?stocks:requested;
    const valid=wanted.map(s=>quotes[s]).filter(q=>q && Number.isFinite(q.price) && q.price>0 &&
      [q.quoteAt,q.receivedAt].every(t=>Number.isFinite(Date.parse(t)) && Date.parse(t)<=now+60000));
    const receipt=Math.max(...valid.map(q=>Date.parse(q.receivedAt)));
    const oldest=Math.min(...valid.map(q=>Date.parse(q.quoteAt)));
    const state=!enabled?"Paused":!valid.length?"Unavailable":error||valid.length<wanted.length?"Partial":
      now-oldest>7*86400000?"Stale":!marketOpen?"Off hours":now-oldest>180000||now-receipt>180000?"Delayed":"Current";
    return {state, last:Number.isFinite(receipt)?receipt:last, oldest, count:valid.length,total:wanted.length};
  }
  if(typeof module!=="undefined"&&module.exports){module.exports={describe,time,compactTime};return;}
  const site=document.getElementById("tmSite"), cmp=document.getElementById("tmCmp");
  const mobileCmp=document.getElementById("tmCmpMobile");
  let last, alive=false, sequence=0;
  function status(ok) {
    alive=ok;
    site.textContent=ok?"● LIVE":"Offline";
    site.dataset.online=String(ok);
  }
  async function check(){
    const id=++sequence;
    if(!navigator.onLine || !/^https?:$/.test(location.protocol))return status(false);
    try {
      const r=await fetch("./dashboard_update_status.js",{cache:"no-store",redirect:"error",signal:AbortSignal.timeout(10000)});
      const ok=r.ok && /\bDASHBOARD_UPDATE_STATUS\s*=/.test(await r.text());
      if(id===sequence)status(ok);
    } catch { if(id===sequence)status(false); }
  }
  document.addEventListener("sectorrs:live-quotes", e=>{
    const v=describe(e.detail,Date.now(),last);
    last=v.last;
    const suffix=v.state==="Current"?"":" · "+v.state;
    cmp.textContent=Number.isFinite(last)?"CMP refreshed "+time(last)+suffix:"CMP · "+v.state;
    cmp.title="Last successful provider receipt. Oldest price "+time(v.oldest);
    if(mobileCmp){
      mobileCmp.textContent=compactTime(last);
      mobileCmp.title=cmp.textContent+" · "+cmp.title;
      mobileCmp.setAttribute("aria-label",mobileCmp.title);
    }
    const health=document.getElementById("tmHealth");
    if(health)health.textContent=(alive?"Website reachable":"Website unconfirmed")+" · "+v.count+"/"+v.total+" prices · "+v.state+" · Last refresh "+time(last)+" · Oldest quote "+time(v.oldest);
    document.querySelectorAll("[data-cmp-symbol]").forEach(el=>{
      const q=e.detail.quotes?.[el.dataset.cmpSymbol];
      el.textContent=q?"CMP ₹"+q.price.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2})+" · "+time(Date.parse(q.quoteAt)):"CMP unavailable";
    });
  });
  addEventListener("online",check);
  addEventListener("offline",()=>{sequence++;status(false)});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)check()});
  setInterval(check,60000);check();
})();
