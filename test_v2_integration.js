const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const panel=require("./trinity_v2_strategy_g_panel.js");
const portfolio=require("./trinity_v2_actual_portfolio.js");
const {valuation,paise,cagrSnapshot,cagrLabel}=require("./trinity_v2_ledger.js");
const {project}=require("./trinity_v2_ema_monitor.js");
const days=["14","15","16","17","18","21","22","23","24","28","29","30","31"].map(d=>"2026-12-"+d);
days.push("2027-01-04","2027-01-05");
const state=panel.empty();
state.sold=days.slice(0,5).map(date=>({date,netPnl:-1,symbol:"S"}));
for(let n=4;n<14;n++){
  const r=panel.riskFor(state,days,days[n]);
  assert.equal(r.remaining,14-n);assert.equal(r.weight,1/6);
}
assert.equal(panel.riskFor(state,days,days[14]).weight,1/3);
state.sold[3].netPnl=0;
assert.equal(panel.riskFor(state,days,days[4]).streak,1);
const data={strategy:"trinity-v2-rs40-ema30-075",version:1,verified:true,date:days[0],prices:{},
  ranked:["A","B","C","D","E"].map((symbol,i)=>({symbol,sector:"XXYZW"[i]}))};
for(let row of data.ranked)data.prices[row.symbol]={fresh:true,ema20:100,close:102};
const env={window:{},location:{origin:""},document:{},URLSearchParams};
vm.runInNewContext(fs.readFileSync("trinity_v2_fresh_recommendations.js","utf8"),env);
const {chooseFresh}=env.window.trinityRecommendationEvidence;
assert.equal(chooseFresh(data).picks.map(x=>x.r.symbol).join(","),"A,C,D");
assert.equal(panel.suggestions(panel.empty(),data).map(r=>r.symbol).join(","),"A,C,D");
assert.equal(chooseFresh({...data,prelaunch:true}).valid,false);
const now=Date.parse("2026-12-15T10:00:00+05:30");
data.prices.A.exitPeriod=30;
const q={price:98,quoteAt:new Date(now).toISOString()};
assert.equal(project("A",q,data,null,true,now).ema,100-4/31);
const live={marketOpen:true,enabled:true,quotes:{A:q}};
const a={cash:3600,basis:17800,positions:[{symbol:"A",quantity:2}]};
assert.deepEqual(valuation(a,live,now),{equity:23200,value:19600,unrealized:1800});
assert.equal(valuation(a,live,now+181000),null);
assert.equal(valuation(a,{...live,marketOpen:false},now),null);
assert.equal(paise("212.02"),21202);
for(const v of ["-1","1.000","0","1e8","0x01","Infinity"])assert.throws(()=>paise(v));
function stats(date){return portfolio.metrics({version:1,startDate:days[1],startAmount:100,marks:[{value:105,date}],flows:[]});}
assert.equal(stats("2027-03-14").annual,null);
assert.ok(stats("2027-03-15").annual>0);
console.log("PASS: V2 selection, 10-session sizing, net reset, EMA30, CMP, paise and annualisation");

// Account CAGR uses the actual net equity (cash + marked open shares), not
// a mean of buy/sell returns; deposits are excluded using the ledger convention.
const inception="2026-12-11",closeDay="2026-12-14";
const position={symbol:"A",quantity:2,basis:17800};
const baseAccount={inception,cash:3600,basis:17800,realized:1400,charges:0,netCapital:20000,
  positions:[position],transactions:[{type:"capital",date:inception,amount:20000},
  {type:"buy",date:inception,symbol:"A",quantity:2},{type:"sell",date:closeDay,symbol:"B",realized:1400}],
  marks:[{date:closeDay,equity:22000}],performance:{since:10,cagr:null},
  lastValuation:{date:closeDay,equity:22000,cash:3600,basis:17800,realized:1400,positions:[{...position,markPrice:9200}]}};
const c=cagrSnapshot(baseAccount,null,now);
assert.equal(c.source,"Verified close");
assert.equal(c.days,3);assert.equal(c.since,10);
assert.ok(Math.abs(c.cagr-(Math.pow(1.1,365.2425/3)-1)*100)<1e-5*c.cagr);
assert.equal(c.provisional,true);assert.match(cagrLabel(c),/^CAGR\*/);
const l=cagrSnapshot(baseAccount,live,now);
assert.equal(l.source,"Live CMP");assert.equal(l.mark.equity,23200);
assert.ok(Math.abs(l.since-16)<1e-9);
assert.equal(l.mark.positions[0].markPrice,9800);
const deposited={...baseAccount,cash:8600,netCapital:25000,
  transactions:[...baseAccount.transactions,{type:"deposit",date:"2026-12-15",amount:5000}]};
assert.ok(Math.abs(cagrSnapshot(deposited,live,now).since-(1.1*28200/27000-1)*100)<1e-9);
const later=Date.parse("2026-12-16T10:00:00+05:30");
assert.equal(cagrSnapshot(deposited,{...live,quotes:{A:{...q,quoteAt:new Date(later).toISOString()}}},later).cagr,null);
assert.equal(cagrSnapshot(deposited,null,now).pending,true);
assert.equal(cagrSnapshot(baseAccount,live,now+181000).source,"Verified close");
assert.equal(cagrSnapshot(baseAccount,{...live,quotes:{}},now).source,"Verified close");
assert.equal(cagrSnapshot({...baseAccount,performance:{since:null}},live,now).cagr,null);
assert.equal(cagrSnapshot({...baseAccount,inception:closeDay},null,now).cagr,null);
assert.ok(Math.abs(cagrSnapshot({...baseAccount,marks:[],performance:{since:null},lastValuation:null},live,now).since-16)<1e-9);
assert.equal(cagrSnapshot({transactions:[]},null,now),null);
assert.equal(cagrLabel(null),"CAGR —");
console.log("PASS: actual account CAGR, short-period provisional, live and verified fallback, cash flows and missing data");
