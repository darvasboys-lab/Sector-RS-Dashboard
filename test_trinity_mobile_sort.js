const assert=require("node:assert/strict");
const {rankDaily,livePulse}=require("./trinity_v2_free_quotes.js");
assert.deepEqual(rankDaily([1.0,2.2,-0.5]),[1,0,2]);
assert.deepEqual(rankDaily([undefined,-2,-1]),[2,1,0]);
assert.deepEqual(rankDaily([0,0,NaN]),[0,1,2]);
assert.deepEqual(rankDaily([null,undefined,NaN]),[0,1,2]);
assert.deepEqual(rankDaily([-1,-3,-2]),[0,2,1]);
assert.deepEqual(rankDaily([]),[]);
console.log("PASS: mobile ranking, missing quotes, negatives and stable ties");
const noon=Date.parse("2026-12-15T06:30:00Z");
assert.equal(livePulse(true,true,noon-1000,noon),true);
assert.equal(livePulse(false,true,noon-1000,noon),false);
assert.equal(livePulse(true,false,noon-1000,noon),false);
assert.equal(livePulse(true,true,noon-121000,noon),false);
const close=Date.parse("2026-12-15T10:00:00Z");
assert.equal(livePulse(true,true,close-1000,close),false);
console.log("PASS: pulse only on fresh open-market status");

// The Home chart's historical mode must use the real cash-flow-adjusted
// account index, not current-stock appreciation or the backtested model.
const {accountHistory,nextChartMode}=require("./trinity_v2_free_quotes.js");
const D=["2026-12-09","2026-12-10","2026-12-11","2026-12-14","2026-12-15","2026-12-16","2026-12-17"];
const curve=[{date:D[2],index:101},{date:D[3],index:102},{date:D[4],index:103},
  {date:D[5],index:101},{date:D[6],index:110}];
const actual={inception:D[2],marks:curve.map(p=>({date:p.date,equity:999999})),performance:{curve,since:10}};
const raw={source:"NSE Indices historical price index",indices:{midsmall400:{name:"NIFTY MIDSMALLCAP 400",
  rows:D.map((d,i)=>[d,100,110,90,100+i])}}};
const approx=(x,y)=>assert.ok(Math.abs(x-y)<1e-9, x+" != "+y);
let mode="1D"; for(const expected of ["3D","1W","1M","6M","VS","1D"]){mode=nextChartMode(mode);assert.equal(mode,expected);}
const three=accountHistory(actual,raw,D,"3D");
assert.equal(three.start,D[3]);assert.equal(three.end,D[6]);assert.equal(three.partial,false);
approx(three.value,100*(110/102-1));
for(const period of ["1W","1M","6M"]){
  const h=accountHistory(actual,raw,D,period);assert.equal(h.partial,true);assert.equal(h.inception,true);
  assert.equal(h.start,D[2]);assert.equal(h.portfolio[0][1],0);
  approx(h.value,10);assert.ok(h.portfolio.every(p=>p[2]>=actual.inception));
}
const vs=accountHistory(actual,raw,D,"VS");
assert.equal(vs.start,actual.inception);assert.equal(vs.inception,true);
assert.equal(vs.benchmark.length,vs.portfolio.length);
approx(vs.value,10);approx(vs.benchmarkValue,100*(106/101-1));
assert.equal(vs.comparisonClipped,false);
// Verified close-only fallback can repair gaps in a stale official OHLC feed.
const fallback={version:1,symbol:"NIFTYMIDSML400.NS",name:"NIFTY MIDSMALLCAP 400",target:D[6],rows:D.slice(2).map((d,i)=>[d,102+i,"Yahoo Finance daily"])};
const repaired=accountHistory(actual,{...raw,indices:{midsmall400:{...raw.indices.midsmall400,rows:raw.indices.midsmall400.rows.slice(0,2)}}},D,"VS",fallback);
approx(repaired.value,10);approx(repaired.benchmarkValue,100*(106/101-1));
assert.equal(repaired.end,D[6]);
assert.equal(accountHistory(actual,null,D,"VS",{...fallback,symbol:"^NSEI"}).value,null);
assert.equal(accountHistory(actual,null,D,"VS",{...fallback,rows:fallback.rows.map(r=>[r[0],r[1],"live"])}).value,null);
approx(accountHistory(actual,null,D,"SINCE").value,10);
const stale={...raw,indices:{midsmall400:{...raw.indices.midsmall400,rows:raw.indices.midsmall400.rows.slice(0,-1)}}};
const staleVs=accountHistory(actual,stale,D,"VS");assert.equal(staleVs.comparisonClipped,true);
assert.equal(staleVs.end,D[5]);approx(staleVs.value,1);
const noBaseline={...raw,indices:{midsmall400:{...raw.indices.midsmall400,rows:raw.indices.midsmall400.rows.slice(2)}}};
const aligned=accountHistory(actual,noBaseline,D,"VS");assert.equal(aligned.inception,false);
assert.equal(aligned.comparisonClipped,true);approx(aligned.value,100*(110/101-1));
assert.equal(accountHistory(actual,{...raw,source:"other"},D,"VS").value,null);
assert.equal(accountHistory({...actual,performance:{curve:[]}},raw,D,"1M").value,null);
assert.equal(accountHistory({...actual,marks:[]},raw,D,"3D").value,null);
const gap={...actual,performance:{curve:curve.filter(p=>p.date!==D[4])}};
assert.equal(accountHistory(gap,raw,D,"3D").portfolio.find(p=>p[2]===D[5])[3],true);
// Exact month-end cutoff is clamped to the last day of the preceding month.
const monthCurve=[{date:"2027-02-28",index:110},{date:"2027-03-31",index:121}];
const older={inception:"2026-12-11",marks:monthCurve,performance:{curve:monthCurve}};
const month=accountHistory(older,null,monthCurve.map(p=>p.date),"1M");
assert.equal(month.start,"2027-02-28");assert.equal(month.partial,false);approx(month.value,10);
console.log("PASS: Home chart cycle, actual account index, partial periods, matched comparison, stale benchmark, missing history and month cutoff");

const {breadthPercent}=require("./trinity_v2_free_quotes.js");
for(const value of [undefined,null,""," ","—","NaN","Infinity","-1","100.1"])
  assert.equal(breadthPercent(value),null);
for(const value of ["0.0","23.4","50.0","64.5","100.0"])
  assert.equal(breadthPercent(value),value+"%");
console.log("PASS: Home breadth matches the detail score and clears missing values");

{
  const {sectorMembers,sectorAverage}=require("./trinity_v2_free_quotes.js");
  const {dailyMark}=require("./trinity_v2_strategy_g_panel.js");
  const members=sectorMembers([["Pharma",0,0,0,0,0,[["A"],["B"],["A"],["C"]]],["IT",0,0,0,0,0,[["D"]]]],"A",s=>s!=="C");
  assert.deepEqual(members,["A","B"]);
  const prices={A:{close:100,fresh:true,changePct:1},B:{close:200,fresh:true,changePct:-.1}};
  const feed={date:"2026-12-21",verified:true,prices};
  const time="2026-12-22T11:00:00+05:30",quotes={A:{price:101,quoteAt:time},B:{price:199.8,quoteAt:time}};
  const live=()=>sectorAverage(members,feed,"2026-12-22",s=>quotes[s],dailyMark,true,Date.parse(time));
  const close=()=>sectorAverage(members,feed,feed.date,()=>null,dailyMark,false,Date.parse(time));
  assert.equal(close(),.45);
  assert.ok(Math.abs(live()-.45)<1e-8);
  quotes.B.quoteAt="2026-12-22T10:50:00+05:30";assert.equal(live(),null);
  quotes.B.quoteAt="2026-12-21T11:00:00+05:30";assert.equal(live(),null);
  prices.B.changePct=-1;assert.equal(close(),0);
  prices.B.changePct=-3;assert.equal(close(),-1);
  prices.B.changePct=null;assert.equal(close(),null);
  feed.retained=true;assert.equal(close(),null);
  assert.equal(sectorAverage(["A"],feed,feed.date,null,dailyMark,false),null);
  console.log("PASS: holding sector average, equal weights, deduplication, eligibility, live and closing sessions, missing and expired quotes");
}
