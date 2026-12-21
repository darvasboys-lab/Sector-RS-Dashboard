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
  // Same start-of-day flow convention as trinity_ledger.performance. The
  // official 90-day performance gate is unchanged; the compact estimate is
  // explicitly provisional before one year. Never average stock returns.
  const istDay=now=>new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Kolkata"}).format(new Date(now));
  function cagrSnapshot(a,live,now=Date.now()){
    if(!a?.inception||!Array.isArray(a.transactions)||!Array.isArray(a.marks))return null;
    const last=a.marks.at(-1),day=istDay(now);
    const flows=a.transactions.filter(r=>["capital","deposit","withdraw"].includes(r.type));
    const flow=r=>r.type==="withdraw"?-r.amount:r.amount;
    let mark=a.lastValuation?.date===last?.date?a.lastValuation:null;
    let asOf=last?.date||null,since=a.performance?.since??null,source="Verified close",quoteTime=null;
    const v=live?.enabled&&live.marketOpen&&!live.error&&(!last||day>last.date)&&
      a.transactions.every(r=>r.date<=day)?valuation(a,live,now):null;
    if(v){
      const prev=last?.date||a.inception;
      const initial=flows.filter(r=>r.date<=a.inception).reduce((sum,r)=>sum+flow(r),0);
      const later=flows.filter(r=>r.date>prev&&r.date<=day);
      const base=(last?.equity??initial)+later.reduce((sum,r)=>sum+flow(r),0);
      const index=last?(Number.isFinite(since)?1+since/100:null):1;
      // A missing cash-flow close invalidates chaining; do not guess a return.
      since=Number.isFinite(index)&&index>=0&&base>0&&later.every(r=>r.date===day)?
        (index*v.equity/base-1)*100:null;
      asOf=day;source="Live CMP";
      quoteTime=a.positions.length?Math.min(...a.positions.map(h=>Date.parse(live.quotes[h.symbol].quoteAt))):null;
      mark={date:day,equity:v.equity,cash:a.cash,basis:a.basis,realized:a.realized,
        charges:a.charges,netCapital:a.netCapital,positions:a.positions.map(h=>({...h,markPrice:Math.round(live.quotes[h.symbol].price*100)}))};
    }
    const days=asOf?(Date.parse(asOf)-Date.parse(a.inception))/86400000:null;
    const power=Number.isFinite(since)&&since>=-100&&days>0?
      Math.expm1(Math.log1p(since/100)*365.2425/days)*100:null;
    const cagr=source==="Verified close"&&days>=90&&Number.isFinite(a.performance?.cagr)?
      a.performance.cagr:Number.isFinite(power)?power:null;
    return {asOf,source,quoteTime,days,since,cagr,provisional:days!==null&&days<365,mark,
      pending:a.transactions.some(r=>!asOf||r.date>asOf)};
  }
  function cagrLabel(s){
    if(!Number.isFinite(s?.cagr))return "CAGR —";
    const n=s.cagr,sign=n>0?"+":"";
    const value=Math.abs(n)>=10000?new Intl.NumberFormat("en-IN",{notation:"compact",maximumFractionDigits:1}).format(n):n.toFixed(1);
    return "CAGR"+(s.provisional?"*":"")+" "+sign+value+"%";
  }
  if(typeof module!=="undefined"&&module.exports){module.exports={paise,valuation,cagrSnapshot,cagrLabel};return;}
  const two=document.querySelector('meta[name="trinity-account"]')?.content==="server-v2-auth";
  const enabled=two||!!document.querySelector('meta[name="trinity-account"][content="server-v2"]');
  const account=window.trinityLedger={enabled,cagrSnapshot,data:null,error:"",view,trade,monitor,cagrButton};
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
  async function sync(op,inline=false){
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
          if(!inline)alert(payload.error||"Review the register and retry.");
          if(response.status===409)setTimeout(()=>sync(),10);
          if(inline)return {rejected:payload.error||"Review Trades before retrying.",conflict:response.status===409};
          return;
        }
        throw Error("Private account unavailable");
      }
      if(payload.unchanged)return;
      if(!Number.isSafeInteger(payload.revision)||!Array.isArray(payload.strategy?.slots))throw Error("Invalid account response");
      account.data=payload;account.error="";lastIntent=null;
      if(!op&&pendingBuy&&payload.transactions?.some(t=>t.id===pendingBuy.id)){
        pendingBuy=null;
        document.getElementById("tmPurchase")?.close();
      }
      notify();
      if(inline)return {saved:true};
      if(op)alert("Saved to the private register.");
    }catch(_){
      if(closed)return;
      account.error="Private account unavailable. Confirmations paused until sync succeeds.";
      if(op&&!inline)alert("Save status uncertain. Check Trades or Cash flows before retrying.");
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
  // Keep a pending intent in memory only. A lost reply must never mint a new
  // operation ID or silently rebase an execution onto a newer account.
  let pendingBuy=null;
  function ledgerStyle(){
    return node("style",`
      :is(#tmPurchase,#tmCapital){box-sizing:border-box;width:min(420px,94vw);max-height:92dvh;overflow:auto;margin:auto;padding:20px;border:1px solid #decba4;border-radius:22px;background:linear-gradient(#fff9e9,#fff 24%);color:#172d31;box-shadow:0 18px 60px #11272c38;font:14px/1.4 system-ui;text-align:left}
      :is(#tmPurchase,#tmCapital)::backdrop{background:#0b1e2a77;backdrop-filter:blur(3px)}
      :is(#tmPurchase,#tmCapital) form{display:grid;gap:12px;margin:0}
      :is(#tmPurchase,#tmCapital) h2{font-size:23px;letter-spacing:-.5px;margin:2px 0}
      :is(#tmPurchase,#tmCapital) small{color:#576267;font-size:12px}
      :is(#tmPurchase,#tmCapital) header>small:first-child{color:#875f15;letter-spacing:1.4px;font-weight:750}
      :is(#tmPurchase,#tmCapital) label{display:grid;gap:5px;min-width:0;color:#36474d;font-weight:600;font-size:13px}
      :is(#tmPurchase,#tmCapital) input{box-sizing:border-box;width:100%;min-width:0;min-height:44px;border:1px solid #ccd5d7;background:white;color:#172d31;border-radius:11px;padding:9px;font:16px system-ui}
      :is(#tmPurchase,#tmCapital) input:focus{outline:2px solid #987323}
      :is(#tmPurchase,#tmCapital) .pair{display:grid;grid-template-columns:1fr 1fr;gap:10px}
      :is(#tmPurchase,#tmCapital) section{background:#f5f7f6;border-radius:14px;padding:12px;display:grid;gap:6px}
      :is(#tmPurchase,#tmCapital) section div{display:flex;justify-content:space-between;gap:6px;font-variant-numeric:tabular-nums;flex-wrap:wrap}
      :is(#tmPurchase,#tmCapital) section div:last-child{border-top:1px solid #dce4e1;padding-top:7px;font-weight:700}
      :is(#tmPurchase,#tmCapital) button{min-height:46px;border:0;border-radius:12px;font:600 14px system-ui;background:#edf1ef;color:#254541}
      :is(#tmPurchase,#tmCapital) button[type=submit]{background:#164c43;color:white}
      :is(#tmPurchase,#tmCapital) button:disabled{opacity:.55}
      :is(#tmPurchase,#tmCapital) [role=alert]{color:#a32821;overflow-wrap:anywhere}
      :is(#tmPurchase,#tmCapital) [role=alert]:empty{display:none}
    `);
  }
  function editStartingCapital(a,old){
    if(closed||document.getElementById("tmCapital"))return;
    const dialog=node("dialog"),form=node("form"),head=node("header");
    dialog.id="tmCapital";dialog.setAttribute("aria-labelledby","tmCapitalTitle");
    const title=node("h2","Edit starting capital");title.id="tmCapitalTitle";
    head.append(node("small","ACTUAL PORTFOLIO"),title,node("small","Original funding date · "+old.date));
    const amount=node("input"),reason=node("input");
    amount.inputMode="decimal";amount.name="amount";
    amount.value=(old.amount/100).toFixed(2);
    reason.name="reason";reason.maxLength=200;reason.placeholder="e.g. Correcting a typo";
    const field=(label,input)=>{const wrap=node("label",label);wrap.append(input);return wrap;};
    const summary=node("section");
    function row(text){
      const line=node("div"),value=node("strong","—");
      line.append(node("span",text),value);summary.append(line);return value;
    }
    row("Previous starting capital").textContent=moneyPaise(old.amount);
    const net=row("New net capital"),cash=row("New available cash");
    const error=node("div");error.setAttribute("role","alert");
    const actions=node("div",undefined,"pair"),cancel=node("button","Cancel"),save=node("button","Save correction");
    cancel.type="button";save.type="submit";actions.append(cancel,save);
    form.autocomplete="off";
    form.append(head,node("small","Correct the original amount only. For money added or withdrawn later, use Cash flows."),
      field("Starting capital (₹)",amount),summary,field("Reason for correction",reason),
      node("small","This recalculates historical balances and returns. Trades stay unchanged."),error,actions);
    dialog.append(ledgerStyle(),form);document.body.append(dialog);
    let sending=false;
    cancel.onclick=()=>dialog.close();
    dialog.oncancel=e=>{if(sending)e.preventDefault();};
    dialog.onclose=()=>dialog.remove();
    function preview(){
      error.textContent="";save.disabled=true;net.textContent=cash.textContent="—";
      const raw=amount.value.trim();
      let value;
      try{
        if(raw.includes(",")&&!/^\d{1,3}(?:,\d{2})*,\d{3}(?:\.\d{1,2})?$/.test(raw))throw Error();
        value=paise(raw.replaceAll(",",""));
      }catch{error.textContent="Enter a positive rupee amount with up to two decimals.";return;}
      const delta=value-old.amount;
      if(!Number.isSafeInteger(a.netCapital+delta)||!Number.isSafeInteger(a.cash+delta)){
        error.textContent="Amount exceeds the ledger limit.";return;
      }
      net.textContent=moneyPaise(a.netCapital+delta);cash.textContent=moneyPaise(a.cash+delta);
      if(a.cash+delta<0||a.transactions.some(t=>t.cashAfter+delta<0)){
        error.textContent="This would leave insufficient cash for an existing transaction.";return;
      }
      save.disabled=!delta||!reason.value.trim();
      return value;
    }
    form.oninput=preview;preview();
    form.onsubmit=async ev=>{
      ev.preventDefault();
      if(closed||sending)return;
      const value=preview();
      if(save.disabled)return;
      if(busy){error.textContent="Portfolio syncing. Try again shortly.";return;}
      if(account.data?.revision!==a.revision||account.error){
        error.textContent="Portfolio changed. Close and reopen this form.";return;
      }
      const op={id:crypto.randomUUID(),revision:a.revision,replace:old.id,reason:reason.value.trim(),
        event:{type:"capital",date:old.date,reference:old.reference,amount:value}};
      sending=true;cancel.disabled=save.disabled=amount.disabled=reason.disabled=true;
      save.textContent="Saving…";
      const result=await sync(op,true);
      if(closed)return;
      sending=false;cancel.disabled=false;cancel.textContent="Close";
      if(result?.saved){
        form.replaceChildren(head,node("strong","Starting capital corrected to "+moneyPaise(value)),cancel);
        cancel.focus();return;
      }
      save.textContent="Save correction";
      error.textContent=result?.rejected||"Save unconfirmed. Check Cash flows before trying again.";
      if(result?.rejected&&!result.conflict)save.disabled=amount.disabled=reason.disabled=false;
    };
    dialog.showModal();amount.select();
  }
  function purchase(h,signal){
    if(closed||document.getElementById("tmPurchase"))return;
    const d=node("dialog");d.id="tmPurchase";
    d.setAttribute("aria-labelledby","tmPurchaseTitle");
    const css=ledgerStyle();
    const form=node("form"),head=node("header"),title=node("h2",h.symbol);
    title.id="tmPurchaseTitle";
    head.append(node("small","RECORD PURCHASE"),title,node("small",h.sector+" · Signal "+signal));
    form.noValidate=true;form.autocomplete="off";form.append(head);
    d.append(css,form);document.body.append(d);
    const field=(parent,label,name,mode,value="")=>{
      const wrap=node("label",label),input=node("input");
      input.name=name;input.value=value;input.inputMode=mode;input.required=true;
      wrap.append(input);parent.append(wrap);return input;
    };
    const date=field(form,"Purchase date","date","none");
    date.type="date";date.removeAttribute("inputmode");date.max=today();date.value=today();
    const pair=node("div",undefined,"pair");form.append(pair);
    const quantity=field(pair,"Shares","quantity","numeric");
    const price=field(pair,"Price per share (₹)","price","decimal");
    const fees=field(form,"Total charges and taxes (₹)","fees","decimal","0");
    const summary=node("section");
    function row(label){
      const line=node("div"),amount=node("strong","—");
      line.append(node("span",label),amount);summary.append(line);return amount;
    }
    const cash=row("Available cash"),cost=row("Total incl. charges"),left=row("Cash after purchase");
    const error=node("div");error.setAttribute("role","alert");
    const actions=node("div",undefined,"pair"),cancel=node("button","Cancel"),save=node("button","Save purchase");
    cancel.type="button";save.type="submit";actions.append(cancel,save);
    form.append(summary,node("small","Reference assigned automatically. Saves to your ledger only. No broker order will be placed."),error,actions);
    const revision=account.data?.revision;
    let sending=false,attempt=null,duplicateReviewed=false;
    function read(){
      const a=account.data;
      cash.textContent=moneyPaise(a?.cash);cost.textContent=left.textContent="—";
      if(!a||account.error)throw Error("Wait for the portfolio to sync, then reopen this form.");
      if(!a.funded)throw Error("Set starting capital in Portfolio → Overview first.");
      if(a.revision!==revision)throw Error("Portfolio changed. Review Trades and reopen this form.");
      if(!date.value||date.value<"2026-12-14"||date.value>today())throw Error("Enter the actual purchase date through today (IST).");
      if(date.value<=signal)throw Error("Purchase must be after the signal on "+signal+".");
      if(!/^[1-9]\d*$/.test(quantity.value.trim())||!Number.isSafeInteger(+quantity.value))throw Error("Enter a whole number of shares above zero.");
      const e={type:"buy",date:date.value,signalDate:signal,symbol:h.symbol,sector:h.sector,quantity:+quantity.value};
      try{e.price=paise(price.value);}catch{throw Error("Enter a positive price with up to two decimals.");}
      try{e.fees=paise(fees.value,true);}catch{throw Error("Enter charges of zero or more with up to two decimals.");}
      const total=e.price*e.quantity+e.fees;
      if(!Number.isSafeInteger(total))throw Error("Check the share quantity and price.");
      cost.textContent=moneyPaise(total);
      if(!a.transactions.some(t=>t.date>e.date)){
        left.textContent=moneyPaise(a.cash-total);
        if(total>a.cash)throw Error("Insufficient cash. Short by "+moneyPaise(total-a.cash)+".");
      }
      return e;
    }
    function update(){
      error.textContent="";
      try{read();}catch(err){if(price.value&&quantity.value)error.textContent=err.message;}
    }
    form.oninput=update;update();
    cancel.onclick=()=>d.close();
    d.oncancel=ev=>{if(sending)ev.preventDefault();};
    d.onclose=()=>d.remove();
    function locked(value){for(const input of form.querySelectorAll("input"))input.disabled=value;}
    function restore(op){
      attempt=op;locked(true);save.textContent="Retry same save";
      const e=op.event;
      date.value=e.date;quantity.value=e.quantity;price.value=(e.price/100).toFixed(2);fees.value=(e.fees/100).toFixed(2);
      update();error.textContent="Save unconfirmed. Check Trades. Retry uses the same reference.";
    }
    if(pendingBuy){
      if(pendingBuy.event.symbol===h.symbol&&pendingBuy.event.signalDate===signal)restore(pendingBuy);
      else{locked(true);save.disabled=true;error.textContent="Check Trades for the pending "+pendingBuy.event.symbol+" purchase before recording another.";}
    }
    form.onsubmit=async ev=>{
      ev.preventDefault();
      if(sending||closed||save.disabled)return;
      if(busy){error.textContent="Portfolio syncing. Try again shortly.";return;}
      if(!pendingBuy){
        let event;
        try{event=read();}catch(err){error.textContent=err.message;return;}
        const same=account.data.transactions.some(t=>t.type==="buy"&&t.symbol===event.symbol&&t.date===event.date&&t.quantity===event.quantity&&t.price===event.price);
        if(same&&!duplicateReviewed){
          error.textContent="A matching purchase exists. Save again only for a separate execution.";
          duplicateReviewed=true;save.textContent="Save separate fill";return;
        }
        if(!attempt)attempt={revision,id:crypto.randomUUID()};
        attempt.event={...event,reference:"BUY-"+attempt.id};
      }
      if(!d.open||!attempt||(pendingBuy&&attempt!==pendingBuy))return;
      sending=true;locked(true);save.disabled=cancel.disabled=true;save.textContent="Saving…";
      pendingBuy=attempt;
      const result=await sync(attempt,true);
      if(closed)return;
      sending=false;cancel.disabled=save.disabled=false;
      if(result?.saved){
        pendingBuy=null;form.replaceChildren(head,node("strong","Purchase saved to Trades."),cancel);
        cancel.textContent="Done";cancel.focus();return;
      }
      if(result?.rejected){
        pendingBuy=null;locked(false);save.textContent="Save purchase";error.textContent=result.rejected;
        if(result.conflict)save.disabled=true;
      }else restore(attempt);
    };
    form.addEventListener("input",()=>{duplicateReviewed=false;save.textContent="Save purchase";});
    d.showModal();
  }
  function trade(type,holding,signal){if(type==="buy")return purchase(holding,signal);edit(type,null,holding,signal);}
  function view(p,{box,line,node,action,money}){
    const a=account.data;
    const cash=x=>money(x/100),pct=x=>Number.isFinite(x)?x.toFixed(2)+"%":"—";
    if(two&&session&&p==="account"){
      const b=box(session.user==="udit"?"Udit":"Aman");
      b.className+=" tm-account-tools";
      button(b,"Sign out",()=>settings("logout"));
      const pair=node("div");pair.className="tm-pair-actions";b.append(pair);
      button(pair,"Pair private Telegram",()=>settings("telegram-pair"));
      button(pair,"Disconnect Telegram",()=>settings("telegram-unlink"));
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
        const capitalRow=line(b,"Net capital",cash(a.netCapital));
        const opening=a.transactions.find(t=>t.type==="capital");
        if(opening?.id&&opening.date>="2026-12-14"){
          capitalRow.classList.add("tm-capital-row");
          const editCapital=action(capitalRow,"Edit",()=>editStartingCapital(a,opening));
          editCapital.type="button";
          editCapital.setAttribute("aria-label","Edit starting capital");
          editCapital.title="Edit starting capital";
        }else if(opening?.date<"2026-12-14"){
          b.append(node("small","Imported opening balance. Use Cash flows for later deposits or withdrawals."));
        }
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
  // Private, read-only drill-down; never included in public feed or local storage.
  let cagrDialog=null;
  const node=(tag,value,cls)=>{
    const n=document.createElement(tag);
    if(value!==undefined)n.textContent=value;
    if(cls)n.className=cls;
    return n;
  };
  const moneyPaise=x=>Number.isFinite(x)?(x/100).toLocaleString("en-IN",{style:"currency",currency:"INR"}):"—";
  const pct=x=>Number.isFinite(x)?(x>0?"+":"")+x.toFixed(2)+"%":"—";
  const tone=x=>x>0?"up":x<0?"down":"flat";
  function cagrButton(){
    const b=node("button",undefined,"sg-personal-cagr");b.type="button";
    b.setAttribute("aria-haspopup","dialog");
    setCagrButton(b);
    b.onclick=()=>openCagr();
    return b;
  }
  function setCagrButton(b){
    const s=account.error?null:cagrSnapshot(account.data,live);
    const label=cagrLabel(s),split=label.indexOf(" ");
    b.replaceChildren(node("span",label.slice(0,split+1),"sg-rate-label"),node("span",label.slice(split+1),"sg-rate-value"));
    b.dataset.tone=tone(s?.cagr);
    b.dataset.long=String(label.length-split-1>7);
    b.setAttribute("aria-label","Personal "+b.textContent+(s?.asOf?" · "+s.source+" "+s.asOf:"")+" · view trade history");
    b.title="Personal CAGR · tap for all confirmed trades";
  }
  function openCagr(){
    if(closed)return;
    if(!cagrDialog){
      cagrDialog=node("dialog",undefined,"tm-personal-cagr-dialog");
      cagrDialog.setAttribute("aria-label","Personal CAGR and trades");
      const head=node("header"),close=node("button","Done");
      close.type="button";close.className="tm-cagr-close";close.onclick=()=>cagrDialog.close();
      head.append(node("h2","Personal CAGR"),close);
      cagrDialog.append(head,node("div",undefined,"tm-cagr-scroll"));
      cagrDialog.addEventListener("click",e=>{if(e.target===cagrDialog)cagrDialog.close();});
      cagrDialog.addEventListener("close",()=>{cagrDialog.querySelector(".tm-cagr-scroll").replaceChildren();});
      document.body.append(cagrDialog);
    }
    renderCagr();
    if(!cagrDialog.open)cagrDialog.showModal();
  }
  function renderCagr(){
    if(!cagrDialog)return;
    const body=cagrDialog.querySelector(".tm-cagr-scroll"),a=account.error?null:account.data;
    const scroll=body.scrollTop;body.replaceChildren();
    if(!a){body.append(node("p",account.error||"Loading private portfolio…"));return;}
    const s=cagrSnapshot(a,live),m=s?.mark;
    const line=(parent,label,value,colour=null)=>{
      const row=node("div",undefined,"tm-cagr-line"),v=node("strong",value);
      if(colour)v.dataset.tone=colour;
      row.append(node("span",label),v);parent.append(row);
    };
    const metric=node("section",undefined,"tm-cagr-metric");
    const value=node("strong",pct(s?.cagr));value.dataset.tone=tone(s?.cagr);
    metric.append(value,node("small",s?.asOf?s.source+" · "+s.asOf:"Awaiting first complete valuation"));
    body.append(metric);
    line(body,"Actual return since first purchase",pct(s?.since),tone(s?.since));
    line(body,"First confirmed purchase",a.inception||"—");
    if(s?.days!==null&&s?.days!==undefined)line(body,"Elapsed days",String(s.days));
    if(m){
      line(body,"Account equity",moneyPaise(m.equity));
      line(body,"Net capital",moneyPaise(m.netCapital));
      line(body,"Cash",moneyPaise(m.cash));
      line(body,"Realised P&L",moneyPaise(m.realized),tone(m.realized));
      const unrealized=m.equity-m.cash-m.basis;
      line(body,"Unrealised P&L",moneyPaise(unrealized),tone(unrealized));
      line(body,"Charges already paid",moneyPaise(m.charges));
      line(body,"Total net P&L",moneyPaise(m.realized+unrealized),tone(m.realized+unrealized));
    }
    const note=!a.inception?"No confirmed purchases yet.":!s?.asOf?"Awaiting a complete verified close or fresh quotes for every open holding.":
      !Number.isFinite(s.since)?"Return withheld: a cash flow lacks a matching valuation.":s.days===0?"CAGR needs at least one elapsed day.":s.provisional?
      "* Provisional annualisation before one year; short periods can produce extreme values.":"Annualised time-weighted account return.";
    body.append(node("p",note+" Cash flows are excluded from return; execution fees are included in net P&L.","tm-cagr-note"));
    if(s?.pending)body.append(node("p","Newer entries are listed below but are not yet included in this valuation.","tm-cagr-note"));
    if(s?.source==="Live CMP"){
      const stamp=Number.isFinite(s.quoteTime)?new Date(s.quoteTime).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",second:"2-digit"})+" IST · ":"";
      body.append(node("p",stamp+"Indicative live valuation; not a verified closing mark.","tm-cagr-note"));
    }
    body.append(node("h3",s?.asOf?"Open positions at valuation":"Current open positions"));
    const holdings=m?.positions||(!s?.asOf?a.positions:[]);
    if(!holdings.length)body.append(node("p",m||!s?.asOf?"No open positions.":"Position breakdown unavailable for this mark.","tm-cagr-note"));
    for(const h of holdings){
      const item=node("div",undefined,"tm-cagr-trade");
      item.append(node("strong",h.symbol),node("small",h.bought+" · "+h.quantity+" shares · OPEN"));
      line(item,"Avg cost incl. fees",moneyPaise(h.basis/h.quantity));
      if(Number.isFinite(h.markPrice)){
        line(item,"Marked price",moneyPaise(h.markPrice));
        const pnl=h.quantity*h.markPrice-h.basis;
        line(item,"Unrealised P&L",moneyPaise(pnl),tone(pnl));
      }
      body.append(item);
    }
    // Show completed position cycles separately while keeping every actual
    // execution below (including partial exits, re-entries and older buys).
    if(s?.pending&&a.positions.length){
      body.append(node("h3","Currently held · latest register"));
      for(const h of a.positions)line(body,h.symbol,h.quantity+" shares");
    }
    const closedTrades=a.strategy?.sold||[];
    body.append(node("h3","Closed positions ("+closedTrades.length+")"));
    if(!closedTrades.length)body.append(node("p","No closed positions.","tm-cagr-note"));
    for(const h of closedTrades.slice().reverse()){
      const item=node("div",undefined,"tm-cagr-trade");
      item.append(node("strong",h.symbol+" · CLOSED"),node("small",h.bought+" → "+h.date+(!s?.asOf||h.date>s.asOf?" · Not yet valued":"")));
      line(item,"Net realised P&L",moneyPaise(h.netPnl*100),tone(h.netPnl));
      body.append(item);
    }
    const rows=a.transactions.filter(r=>r.symbol).slice().reverse();
    body.append(node("h3","All confirmed trades ("+rows.length+")"));
    if(!rows.length)body.append(node("p","No confirmed trades.","tm-cagr-note"));
    for(const r of rows){
      const item=node("div",undefined,"tm-cagr-trade");
      const side=r.type==="sell"?"SELL":"BUY";
      item.append(node("strong",r.symbol+" · "+side),node("small",r.date+" · "+r.quantity+" shares"+(!s?.asOf||r.date>s.asOf?" · Not yet valued":"")));
      line(item,"Execution",moneyPaise(r.price));
      line(item,"Charges",moneyPaise(r.fees));
      if(r.type==="sell")line(item,"Realised P&L",moneyPaise(r.realized),tone(r.realized));
      body.append(item);
    }
    body.scrollTop=scroll;
  }
  window.addEventListener("ledgerChanged",refreshCagr);
  window.addEventListener("hashchange",()=>{if(cagrDialog?.open)cagrDialog.close();});
  function refreshCagr(){
    document.querySelectorAll(".sg-personal-cagr").forEach(setCagrButton);
    if(cagrDialog?.open)renderCagr();
  }
  function refreshValues(){
    refreshCagr();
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
