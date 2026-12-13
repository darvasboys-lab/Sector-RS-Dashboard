/* Actual account value ledger. Manual whole-portfolio marks; never derived from model or Gem ranks. */
(function(){
  "use strict";
  const KEY="SectorRS.trinityV2.actualPortfolio.v1";
  const validDate=d=>typeof d==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d+"T00:00:00Z"))&&new Date(d+"T00:00:00Z").toISOString().slice(0,10)===d;
  const day=(a,b)=>(Date.parse(b+"T00:00:00Z")-Date.parse(a+"T00:00:00Z"))/86400000;
  const money=x=>typeof x==="number"&&Number.isFinite(x)&&x>=0;
  const today=()=>new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date()).filter(p=>p.type!=="literal").reduce((o,p)=>(o[p.type]=p.value,o),{});
  function todayISO(){const t=today();return t.year+"-"+t.month+"-"+t.day;}
  function validate(s){
    if(!s||s.version!==1||!validDate(s.startDate)||!money(s.startAmount)||s.startAmount<=0||!Array.isArray(s.marks)||!Array.isArray(s.flows))throw Error("Invalid portfolio ledger");
    if(s.marks.some((m,i)=>!validDate(m.date)||m.date<s.startDate||!money(m.value)||(i&&m.date<=s.marks[i-1].date)))throw Error("Invalid valuation history");
    if(s.flows.some(f=>!validDate(f.date)||f.date<s.startDate||!Number.isFinite(f.amount)||f.amount===0))throw Error("Invalid cash-flow history");
    return s;
  }
  // Solve in log(1+r) space only for a conventional, single-sign-change
  // cash-flow stream. Otherwise do not publish an ambiguous XIRR.
  function xirr(entries){
    const merged=new Map();
    for(const e of entries)merged.set(e.date,(merged.get(e.date)||0)+e.amount);
    const rows=[...merged].sort((a,b)=>a[0].localeCompare(b[0])).filter(r=>r[1]!==0);
    if(rows.length<2||rows[0][1]>=0||rows.at(-1)[1]<=0||rows.slice(1).filter((r,i)=>Math.sign(r[1])!==Math.sign(rows[i][1])).length!==1)return null;
    const f=z=>rows.reduce((sum,[d,v])=>sum+v*Math.exp(-z*day(rows[0][0],d)/365),0);
    let lo=-30,hi=30,fl=f(lo),fh=f(hi);
    if(!(fl>0&&fh<0))return null;
    for(let i=0;i<100;i++){const mid=(lo+hi)/2;if(f(mid)>0)lo=mid;else hi=mid;}
    const r=100*Math.expm1((lo+hi)/2);return Number.isFinite(r)?r:null;
  }
  function metrics(s){
    validate(s);
    const mark=s.marks.at(-1)||{date:s.startDate,value:s.startAmount};
    const pending=s.flows.some(f=>f.date>mark.date)||(mark.flowCount||0)!==s.flows.length;
    const flows=s.flows.filter(f=>f.date<=mark.date);
    const deposits=flows.reduce((v,f)=>v+Math.max(0,f.amount),0),withdrawals=flows.reduce((v,f)=>v+Math.max(0,-f.amount),0);
    const netCapital=s.startAmount+deposits-withdrawals,pnl=mark.value-netCapital,days=day(s.startDate,mark.date);
    let annual=null;
    if(!pending&&days>=90){
      if(!flows.length)annual=mark.value===0?-100:100*Math.expm1(Math.log(mark.value/s.startAmount)*365.2425/days);
      else annual=xirr([{date:s.startDate,amount:-s.startAmount},...flows.map(f=>({date:f.date,amount:-f.amount})),{date:mark.date,amount:mark.value}]);
    }
    if(!Number.isFinite(annual))annual=null;
    return {mark,pending,netCapital,pnl:pending?null:pnl,days,annual,method:flows.length?"XIRR":"CAGR",returnPct:!pending&&!flows.length?100*(mark.value/s.startAmount-1):null,deposits,withdrawals};
  }
  // Stock-only marks from actual executions. Never infer account cash or liabilities.
  function stockMetrics(slots,live,now=Date.now()){
    const held=Array.isArray(slots)?slots.filter(Boolean):[];
    const rows=held.map(h=>{
      const fs=h.actualFills;
      if(!Array.isArray(fs)||!fs.length||fs.some(f=>!Number.isSafeInteger(f.quantity)||f.quantity<=0||!Number.isSafeInteger(f.pricePaise)||f.pricePaise<=0))return null;
      const quantity=fs.reduce((a,f)=>a+f.quantity,0),paise=fs.reduce((a,f)=>a+f.quantity*f.pricePaise,0);
      if(!Number.isSafeInteger(quantity)||!Number.isSafeInteger(paise))return null;
      const cost=paise/100,q=live?.quotes?.[h.symbol],at=Date.parse(q?.quoteAt),age=(now-at)/1000;
      const valid=live?.enabled&&Number.isFinite(q?.price)&&q.price>0&&age>=-60&&age<=(live.marketOpen?180:7*86400);
      const date=valid?new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date(at)).filter(p=>p.type!=="literal").reduce((o,p)=>(o[p.type]=p.value,o),{}):null;
      const quoteDate=date?date.year+"-"+date.month+"-"+date.day:null;
      const usable=valid&&validDate(h.bought)&&quoteDate>=h.bought;
      return {symbol:h.symbol,quantity,cost,at:usable?at:null,date:usable?quoteDate:null,value:usable?q.price*quantity:null};
    });
    const filled=rows.filter(Boolean),complete=held.length>0&&filled.length===held.length;
    const priced=filled.filter(r=>r.value!==null);
    const aligned=complete&&priced.length===held.length&&new Set(priced.map(r=>r.date)).size===1;
    const cost=complete?filled.reduce((a,r)=>a+r.cost,0):null;
    const value=aligned?priced.reduce((a,r)=>a+r.value,0):null;
    const pnl=value===null?null:value-cost;
    return {count:held.length,filled:filled.length,priced:priced.length,cost,value,pnl,returnPct:pnl===null||!cost?null:100*pnl/cost,at:aligned?Math.min(...priced.map(r=>r.at)):null,rows:filled};
  }
  if(typeof module!=="undefined"&&module.exports){module.exports={metrics,xirr,validate,stockMetrics};return;}
  if(window.trinityLedger?.enabled)return;
  const root=document.getElementById("trinityPerformance");if(!root)return;
  const el=(tag,cls,txt)=>{const n=document.createElement(tag);n.className=cls||"";if(txt!==undefined)n.textContent=txt;return n;};
  const section=el("section","tp-actual");section.id="trinityActualPortfolio";
  root.insertBefore(section,root.querySelector(".tp-model"));
  const rupee=x=>x===null?"—":(x<0?"−":"")+"₹"+Math.abs(x).toLocaleString("en-IN",{maximumFractionDigits:2});
  const pct=x=>x===null?"—":(x>0?"+":"")+x.toFixed(2)+"%";
  const tone=x=>x===null?"tp-empty":x>0?"tp-up":x<0?"tp-down":"";
  function read(){const raw=localStorage.getItem(KEY);return raw?validate(JSON.parse(raw)):null;}
  function write(s){validate(s);localStorage.setItem(KEY,JSON.stringify(s));render();window.dispatchEvent(new Event("ledgerChanged"));}
  function askDate(label,def,min){const d=prompt(label,def);if(d===null)return null;if(!validDate(d)||d<min||d>todayISO()){alert("Enter a valid date between "+min+" and today.");return null;}return d;}
  function askNumber(label,def,positive=false){const v=prompt(label,def);if(v===null)return null;const n=Number(v.replace(/,/g,""));if(!v.trim()||!money(n)||(positive&&n<=0)){alert("Enter a valid "+(positive?"positive ":"")+"amount in rupees.");return null;}return n;}
  function button(label,fn){const b=el("button","tp-actual-button",label);b.type="button";b.onclick=()=>{try{fn();}catch(e){alert("Portfolio not saved: "+e.message);}};return b;}
  function setup(){
    if(read())return;
    const date=askDate("Starting valuation date (YYYY-MM-DD)","2026-12-14","1900-01-01");if(date===null)return;
    const amount=askNumber("Starting net portfolio value in rupees (stocks plus cash; exclude outside accounts)","",true);if(amount===null)return;
    write({version:1,startDate:date,startAmount:amount,marks:[],flows:[]});
  }
  function valuation(){
    const s=read();if(!s)return;
    const last=s.marks.at(-1)||{date:s.startDate,value:s.startAmount};
    const date=askDate("Valuation date (YYYY-MM-DD)",todayISO(),s.startDate);if(date===null)return;
    const value=askNumber("Actual total net portfolio valuation in rupees, including cash and realized proceeds; subtract liabilities",String(last.value));if(value===null)return;
    if(s.marks.some(m=>m.date===date)&&!confirm("Replace the saved valuation for "+date+"?"))return;
    s.marks=s.marks.filter(m=>m.date!==date);s.marks.push({date,value,flowCount:s.flows.length});s.marks.sort((a,b)=>a.date.localeCompare(b.date));write(s);
  }
  function flow(sign){
    const s=read();if(!s)return;
    const date=askDate("External "+(sign>0?"deposit":"withdrawal")+" date (YYYY-MM-DD)",todayISO(),s.startDate);if(date===null)return;
    const amount=askNumber("External "+(sign>0?"deposit":"withdrawal")+" amount in rupees. Do not enter proceeds of a stock sale.","",true);if(amount===null)return;
    if(!confirm("Record "+rupee(amount)+" "+(sign>0?"deposit":"withdrawal")+" on "+date+"?"))return;
    s.flows.push({date,amount:sign*amount});write(s);
  }
  let lastLive=null;
  function renderStock(){
    const panel=section.querySelector("#trinityActualStockMarks");if(!panel)return;
    let slots;try{const raw=localStorage.getItem("SectorRS.trinityV2.strategyG.v1");slots=raw?JSON.parse(raw).slots:[];}catch(_){slots=[];}
    const m=stockMetrics(slots,lastLive),grid=el("div","tp-actual-grid");
    function tile(label,value,cls="",sub=""){const t=el("div","tp-tile");t.append(el("span","tp-muted",label),el("strong",cls,value));if(sub)t.append(el("small","tp-formula",sub));grid.append(t);}
    const stamp=m.at===null?"Awaiting aligned quotes":new Date(m.at).toLocaleString("en-GB",{timeZone:"Asia/Kolkata",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",hour12:false})+" IST";
    tile("Invested in stocks",rupee(m.cost),"",m.filled+"/"+m.count+" holdings recorded");
    tile("Current stock value",rupee(m.value),"",stamp);
    tile("Unrealized P&L",rupee(m.pnl),tone(m.pnl),"Before charges");
    tile("Stock return since buy",pct(m.returnPct),tone(m.returnPct),"Cost weighted");
    panel.replaceChildren(grid);
    if(m.count&&m.filled!==m.count)panel.append(el("div","tp-muted","Actual purchase data not yet saved for "+(m.count-m.filled)+" holding(s)."));
    else if(m.count&&m.value===null)panel.append(el("div","tp-muted","Waiting for usable same-session quotes for every holding. "+m.priced+"/"+m.count+" available."));
    else if(m.value!==null)panel.append(el("div","tp-muted",(lastLive?.marketOpen?"Indicative intraday prices":"Last available quote session")+" · "+stamp+" · stock-only, excludes cash, liabilities, fees and realized P&L."));
    else panel.append(el("div","tp-muted","No confirmed holdings."));
  }
  document.addEventListener("sectorrs:live-quotes",e=>{lastLive=e.detail;renderStock();});
  document.addEventListener("sectorrs:strategy-g-rendered",renderStock);
  function render(){
    section.replaceChildren();
    const head=el("div","tp-actual-head");head.append(el("strong","","My Portfolio · Actual valuation"));
    section.append(head);
    const livePanel=el("div","");livePanel.id="trinityActualStockMarks";section.append(livePanel);renderStock();
    const ledger=el("details","tp-actual-history");ledger.append(el("summary","tp-muted","Account history & cash flows"));section.append(ledger);
    let s;try{s=read();}catch(e){section.append(el("div","tp-muted","Saved ledger unreadable. Restore browser backup; no data overwritten."));return;}
    if(!s){head.append(button("Set starting capital",setup));section.append(el("div","tp-muted","Enter your actual starting capital and then update net valuation. No simulated or retrospective profit."));return;}
    const m=metrics(s),tools=el("div","tp-actual-actions");tools.append(button("Update valuation",valuation),button("+ Add funds",()=>flow(1)),button("− Withdraw",()=>flow(-1)));ledger.append(tools);
    const grid=el("div","tp-actual-grid");
    function tile(label,value,cls="",sub=""){const t=el("div","tp-tile");t.append(el("span","tp-muted",label),el("strong",cls,value));if(sub)t.append(el("small","tp-formula",sub));grid.append(t);}
    tile("Starting capital",rupee(s.startAmount),"",s.startDate);
    tile("Net invested",rupee(m.pending?null:m.netCapital),"","Deposits less withdrawals");
    tile("Last confirmed net account value",rupee(m.mark.value),"",m.mark.date);
    tile("Account P&L at saved valuation",rupee(m.pnl),tone(m.pnl));
    tile("Total return",pct(m.returnPct),tone(m.returnPct),s.flows.length?"See cash-flow-adjusted XIRR":"Since start");
    if(m.days>=90)tile("Earned "+m.method,pct(m.annual),tone(m.annual),m.days<365?"Annualized · provisional":"Annualized");
    ledger.append(grid,el("div","tp-muted",m.pending?"Cash flow recorded since last valuation: update net value before calculating returns.":"Manual account marks · Include cash, stocks and liabilities · Trades within portfolio do not reset returns · "+(s.flows.length?"XIRR uses dated external cash flows; unavailable if no unique conventional solution.":"CAGR uses starting and latest net values; unavailable on start day.")));
    const history=el("details","tp-actual-history"),summary=el("summary","tp-muted","Valuation & cash-flow history");history.append(summary);
    const rows=[{date:s.startDate,label:"Starting capital",value:s.startAmount},...s.marks.map(v=>({date:v.date,label:"Valuation",value:v.value})),...s.flows.map(f=>({date:f.date,label:f.amount>0?"Deposit":"Withdrawal",value:f.amount}))].sort((a,b)=>b.date.localeCompare(a.date));
    for(const row of rows){const line=el("div","tp-actual-history-row");line.append(el("span","",row.date+" · "+row.label),el("strong","",rupee(row.value)));history.append(line);}
    ledger.append(history);
  }
  render();window.addEventListener("storage",e=>{if(e.key===KEY)render();else if(e.key==="SectorRS.trinityV2.strategyG.v1")renderStock();});
})();
