/* The release builder enables the private account only behind the owner proxy.
   Once enabled, an unavailable service never falls back to browser holdings. */
(function(){
  "use strict";
  function paise(raw, zero=false){
    if(typeof raw!=="string"||!/^\d+(\.\d{1,2})?$/.test(raw.trim()))throw Error("Use rupees with at most two decimals.");
    const [whole,fraction=""]=raw.trim().split(".");
    const v=Number(whole)*100+Number(fraction.padEnd(2,"0"));
    if(!Number.isSafeInteger(v)||v<(zero?0:1))throw Error("Check the amount.");
    return v;
  }
  function valuation(account,live,now=Date.now()){
    let value=0;
    for(const h of account.positions){
      const q=live?.quotes?.[h.symbol],age=now-Date.parse(q?.quoteAt);
      if(!live?.enabled||!live.marketOpen||live.error||!(age>=-5000&&age<=180000)||
         !Number.isFinite(q?.price)||q.price<=0)return null;
      value+=h.quantity*Math.round(100*q.price);
    }
    if(!Number.isSafeInteger(value+account.cash))return null;
    return {value,equity:account.cash+value,unrealized:value-account.basis};
  }
  if(typeof module!=="undefined"&&module.exports){module.exports={paise,valuation};return;}
  const two=document.querySelector('meta[name="trinity-account"]')?.content==="server-v2-auth";
  const enabled=two||!!document.querySelector('meta[name="trinity-account"][content="server-v2"]');
  const account=window.trinityLedger={enabled,data:null,error:"",view,trade,monitor};
  if(!enabled)return;
  if(two)account.preferenceKey=key=>{
    if(!session||closed)throw Error("Sign in first");
    return session.user+"."+key;
  };
  const endpoint="/api/trinity-v2/ledger";
  let busy=false,live=null,lastIntent=null;
  const notify=()=>window.dispatchEvent(new Event("ledgerChanged"));
  const today=()=>new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Kolkata"}).format(new Date());
  let session=null,closed=false;
  const channel=two&&"BroadcastChannel" in window?new BroadcastChannel("trinity-session"):null;
  function clear(){
    closed=true;
    account.data=session=live=lastIntent=null;
    document.body?.replaceChildren();
  }
  function leave(){
    clear();
    location.replace("/login");
  }
  if(two){
    if(channel)channel.onmessage=leave;
    window.addEventListener("pagehide",clear);
    window.addEventListener("pageshow",e=>{if(e.persisted)location.reload();});
  }
  async function settings(path,body={}){
    if(!session||closed)return;
    try{
      const r=await fetch("/api/trinity-v2/auth/"+path,{method:"POST",cache:"no-store",redirect:"error",
        headers:{"Content-Type":"application/json","X-Trinity-Action":"auth-v2","X-Trinity-CSRF":session.csrf},
        body:JSON.stringify(body),signal:AbortSignal.timeout(12000)});
      if(closed)return;
      if(r.status===401)return leave();
      const result=await r.json();
      if(closed)return;
      if(!r.ok)return alert(result.error||"Please try again.");
      if(result.pair)return alert("Send privately to the bot within 10 minutes. Never post in a group.\n/linkme "+result.pair);
      if(path==="telegram-unlink")return alert("Private Telegram disconnected.");
      channel?.postMessage("changed");
      leave();
    }catch{alert("Account update unconfirmed. Please retry.");}
  }
  function monitor(symbol,data){
    if(account.error||!account.data)return null;
    const h=account.data.positions.find(p=>p.symbol===symbol);
    if(!h)return {period:20,data};
    const sig=window.trinityV2Signal.signal(h,data,!!data?.verified&&!data.retained&&!data.prelaunch);
    if(sig.label!=="HOLD")return null;
    if(sig.ema===20)return {period:20,data};
    const p=data.prices[symbol];
    return {period:30,data:{...data,prices:{...data.prices,[symbol]:{...p,ema20:p.ema30,exitPeriod:30}}}};
  }
  async function sync(op){
    if(closed)return;
    if(busy){if(op)alert("Account sync in progress. Review and retry.");return;}
    busy=true;
    const headers={"X-Trinity-Action":"ledger-v2"};
    if(op)headers["Content-Type"]="application/json";
    else if(account.data&&!account.error)headers["X-Trinity-Revision"]=String(account.data.revision);
    try{
      if(two){
        if(!session){
          const r=await fetch("/api/trinity-v2/auth/session",{cache:"no-store",redirect:"error",signal:AbortSignal.timeout(12000)});
          if(!r.ok)throw Error();
          const current=await r.json();
          if(closed)return;
          if(!current.authenticated||!current.csrf)return leave();
          session=current;
          window.dispatchEvent(new Event("trinityPreferences"));
        }
        headers["X-Trinity-CSRF"]=session.csrf;
      }
      const response=await fetch(endpoint,{method:op?"POST":"GET",credentials:"same-origin",cache:"no-store",redirect:"error",
        headers,body:op?JSON.stringify(op):undefined,signal:AbortSignal.timeout(12000)});
      if(two&&response.status===401)return leave();
      const payload=await response.json();
      if(closed)return;
      if(!response.ok){
        if(op&&[400,409].includes(response.status)){
          alert(payload.error||"Review the register and retry.");
          if(response.status===409)setTimeout(()=>sync(),10);
          return;
        }
        throw Error("Private account unavailable");
      }
      if(payload.unchanged)return;
      if(!Number.isSafeInteger(payload.revision)||!Array.isArray(payload.strategy?.slots))throw Error("Invalid account response");
      account.data=payload;account.error="";lastIntent=null;
      notify();
      if(op)alert("Saved to the private register.");
    }catch(_){
      if(closed)return;
      account.error="Private account unavailable. Confirmations paused until sync succeeds.";
      if(op)alert("Save status uncertain. Check Trades or Cash flows before retrying.");
      account.data=null;notify();
    }finally{busy=false;}
  }
  function ask(label,initial=""){
    const v=prompt(label,String(initial));
    if(v===null)throw null;
    if(!v.trim())throw Error("An entry is required.");
    return v.trim();
  }
  function post(event,old){
    const base={event,revision:account.data.revision};
    if(old){
      base.replace=old.id;
      base.reason=ask("Reason for correction. The original record will remain in the audit history.");
    }
    const details=event.type==="void"?"Void "+old.reference:event.type+" · "+event.date+" · "+
      (event.symbol?event.quantity+" × "+event.symbol+" @ ₹"+(event.price/100).toFixed(2)+" · charges ₹"+(event.fees/100).toFixed(2):"₹"+(event.amount/100).toFixed(2));
    if(!confirm(details+"\nSave this actual transaction? No broker order is placed."))return;
    const fingerprint=JSON.stringify(base);
    if(lastIntent?.fingerprint!==fingerprint)lastIntent={fingerprint,id:crypto.randomUUID()};
    sync({...base,id:lastIntent.id});
  }
  function edit(type,old,h,signal){
    try{
      if(!account.data||account.error||busy)throw Error("Wait for account sync.");
      if(type==="void")return post({type,date:old.date},old);
      if(type!=="capital"&&!account.data.funded)throw Error("Set starting capital in Portfolio → Overview first.");
      const e={type,date:ask("Actual transaction date · YYYY-MM-DD",old?.date||today())};
      if(type==="buy"||type==="sell"){
        e.symbol=h.symbol;
        if(type==="buy"){
          e.sector=h.sector;
          e.signalDate=signal;
          if(old)e.signalDate=ask("Original signal date · YYYY-MM-DD",signal);
          if(e.date<=e.signalDate)throw Error("Enter an executed purchase after the verified signal date.");
        }
        const quantity=ask("Executed share quantity for "+e.symbol,old?.quantity|| (type==="sell"?h.quantity:""));
        if(!/^[1-9]\d*$/.test(quantity)||!Number.isSafeInteger(+quantity))throw Error("Use a positive whole number.");
        e.quantity=+quantity;
        e.price=paise(ask("Actual execution price per share · ₹",old?old.price/100:""));
        e.fees=paise(ask("Total brokerage, taxes and other charges · ₹",old?old.fees/100:0),true);
      }else e.amount=paise(ask("Amount · ₹",old?old.amount/100:""));
      e.reference=ask("Unique execution or cash reference. Reuse it when retrying the same entry.",old?.reference||"");
      post(e,old);
    }catch(err){if(err)alert(err.message);}
  }
  function trade(type,holding,signal){edit(type,null,holding,signal);}
  function view(p,{box,line,node,action,money}){
    const a=account.data;
    const cash=x=>money(x/100),pct=x=>Number.isFinite(x)?x.toFixed(2)+"%":"—";
    if(two&&session&&p==="account"){
      const b=box(session.user==="udit"?"Udit":"Aman");
      button(b,"Sign out",()=>settings("logout"));
      button(b,"Pair private Telegram",()=>settings("telegram-pair"));
      button(b,"Disconnect Telegram",()=>settings("telegram-unlink"));
      const d=node("details"),f=node("form");
      d.append(node("summary","Change password"),f);b.append(d);
      const inputs=["Current password","New password (12–128 characters)"].map((label,i)=>{
        const el=document.createElement("input");
        el.type="password";el.placeholder=label;el.required=true;el.maxLength=128;el.minLength=i?12:8;el.pattern=i?".{12,128}":"[0-9]{8}|.{12,128}";
        el.setAttribute("aria-label",label);el.autocomplete=i?"new-password":"current-password";
        el.style.cssText="display:block;width:100%;box-sizing:border-box;padding:12px;margin:8px 0;font-size:16px";
        f.append(el);return el;
      });
      f.append(node("button","Save password"));
      f.onsubmit=e=>{
        e.preventDefault();
        settings("change-password",{current:inputs[0].value,password:inputs[1].value});f.reset();
      };
    }
    if(!a||account.error){
      const b=box("Private portfolio");
      b.append(node("p",account.error||"Loading confirmed transactions…"));
      action(b,"Refresh",()=>sync());return;
    }
    function button(b,label,fn){action(b,label,fn).type="button";}
    function valuationLine(b,label,k){
      const r=line(b,label,"—");
      r.lastChild.dataset.valuation=k;
    }
    if(p==="account"){
      const b=box("Actual portfolio");
      if(!a.funded)button(b,"Set starting capital",()=>edit("capital"));
      else{
        line(b,"First purchase",a.inception||"Awaiting confirmation");
        line(b,"Net capital",cash(a.netCapital));
        line(b,"Available cash",cash(a.cash));
        line(b,"Open cost incl. fees",cash(a.basis));
        line(b,"Realised P&L",cash(a.realized));
        line(b,"Charges paid",cash(a.charges));
        valuationLine(b,"Unrealised P&L · CMP","unrealized");
        valuationLine(b,"Equity · CMP","equity");
        const mark=a.marks.at(-1);
        if(mark)line(b,"Verified close · "+mark.date,cash(mark.equity));
        if(a.positions.length)b.append(node("small","CMP valuation requires fresh quotes for all open positions during the session."));
      }
      line(b,"Private register","Revision "+a.revision);
      button(b,"Refresh",()=>sync());
    }else if(p==="holdings"){
      const b=box("Confirmed holdings");
      if(!a.positions.length)b.append(node("p","Confirm your first actual purchase on Home."));
      for(const h of a.positions){
        const r=line(b,h.symbol,h.quantity+" shares · avg incl. fees "+cash(h.basis/h.quantity));
        r.firstChild.append(node("small",h.bought+" · "+h.sector));
        button(b,"Add fill · "+h.symbol,()=>trade("buy",h,h.signalDate));
        button(b,"Sell · "+h.symbol,()=>trade("sell",h));
      }
      valuationLine(b,"Market value · CMP","value");
    }else if(p==="performance"){
      const b=box("Actual returns"),v=a.performance;
      if(!a.marks.length)b.append(node("p","Waiting for a verified close after your first purchase."));
      else{
        line(b,"Through",a.marks.at(-1).date);
        line(b,"Last marked period",pct(v.lastMove));
        line(b,"Since first purchase",pct(v.since));
        line(b,"Maximum drawdown",pct(v.drawdown));
        if(v.cagr!==null)line(b,"Annualised time-weighted return",pct(v.cagr));
        if(v.xirr!==null)line(b,"XIRR",pct(v.xirr));
        if(!v.curve.length)b.append(node("p","A cash flow lacks a matching close. Time-weighted metrics are withheld."));
        if(v.curve.length>1){
          const points=v.curve.map(m=>m.index),lo=Math.min(...points),hi=Math.max(...points);
          const chart=node("div");
          chart.innerHTML='<svg viewBox="0 0 320 110" role="img" aria-label="Cash-flow adjusted equity"><polyline stroke="#198062" stroke-width="2" fill="none" points="'+points.map((x,i)=>[5+310*i/(points.length-1),100-90*(x-lo)/(hi-lo||1)].join(",")).join(" ")+'"/></svg>';
          b.append(chart);
        }
        b.append(node("small","Cash flows use the start of the day. Annualised figures require 90 elapsed days."));
      }
    }else {
      const b=box(p==="cash"?"Cash flows":"Confirmed trades");
      if(p==="cash"&&a.funded){
        button(b,"Deposit",()=>edit("deposit"));button(b,"Withdraw",()=>edit("withdraw"));
      }
      const rows=a.transactions.filter(r=>(p==="cash")===!r.symbol);
      if(!rows.length)b.append(node("p","No confirmed entries."));
      for(const r of rows.reverse()){
        const d=node("details"),title=node("summary",r.date+" · "+r.type+" · "+(r.symbol?r.symbol+" × "+r.quantity:cash(r.amount)));
        d.append(title);b.append(d);line(d,"Reference",r.reference);
        if(r.symbol){line(d,"Execution",cash(r.price));line(d,"Charges",cash(r.fees));}
        if(r.realized!==undefined)line(d,"Realised P&L",cash(r.realized));
        line(d,"Cash after entry",cash(r.cashAfter));
        button(d,"Correct",()=>edit(r.type,r,r,r.signalDate));
        button(d,"Void entry",()=>{try{post({type:"void",date:r.date},r);}catch(err){if(err)alert(err.message);}});
      }
      const audit=node("details");audit.append(node("summary","Correction history"));
      for(const row of a.audit.filter(r=>r.replace)){
        const prior=a.audit.find(x=>x.id===row.replace);
        if((p==="cash")===!prior.event.symbol){
          line(audit,prior.event.reference,row.reason);
          const old=prior.event;
          audit.append(node("small",old.date+" · "+old.type+" · "+(old.symbol?old.symbol+" × "+old.quantity+" @ "+cash(old.price)+" · charges "+cash(old.fees):cash(old.amount))+" · "+row.recorded));
        }
      }
      if(audit.children.length>1)b.append(audit);
    }
    refreshValues();
  }
  function refreshValues(){
    const v=account.data&&valuation(account.data,live);
    document.querySelectorAll("#uni [data-valuation]").forEach(n=>{
      const x=v?.[n.dataset.valuation];
      n.textContent=Number.isFinite(x)?(x/100).toLocaleString("en-IN",{style:"currency",currency:"INR"}):"—";
    });
  }
  document.addEventListener("sectorrs:live-quotes",e=>{live=e.detail;refreshValues();});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)sync();});
  window.addEventListener("load",()=>sync(),{once:true});
  setInterval(()=>{if(!document.hidden){refreshValues();sync();}},30000);
})();
