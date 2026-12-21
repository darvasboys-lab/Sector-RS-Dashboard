const assert = require('node:assert/strict');
const {describe,time,compactTime} = require('./trinity_status.js');
const {emerging} = require('./trinity_market_header.js');
const now = Date.parse('2026-12-11T04:40:00Z');
const q = {price:123,quoteAt:new Date(now-30000).toISOString(),receivedAt:new Date(now-15000).toISOString()};
const data = {enabled:true,marketOpen:true,requested:['INDEX:NIFTY50','SBC'],quotes:{SBC:q}};
const last = describe(data,now).last;
assert.equal(last,now-15000);
assert.match(time(last),/10:09:45 IST/);
assert.equal(compactTime(last),'CMP 10:09:45');
assert.equal(compactTime(undefined),'CMP —');
assert.equal(compactTime(Date.parse('2026-12-11T18:30:01Z')),'CMP 00:00:01');
assert.equal(describe(data,now).state,'Current');
assert.equal(describe(data,now+185000).state,'Delayed');
assert.equal(describe({...data,marketOpen:false},now).state,'Off hours');
assert.equal(describe({...data,requested:['SBC','ABC']},now).state,'Partial');
assert.equal(describe({...data,enabled:false},now).state,'Paused');
for(const quotes of [{},{'INDEX:NIFTY50':q},{SBC:{...q,price:0}},{SBC:{...q,receivedAt:'bad'}}]){
  const result=describe({...data,quotes},now,last);
  assert.equal(result.last,last);
  assert.equal(compactTime(result.last),'CMP 10:09:45');
  assert.equal(result.state,'Unavailable');
}
const daily_dates=['07','08','09','10','11'].map(day=>['2026-12-'+day]);
const snapshots={};
for(const [i,[day]] of daily_dates.entries()){
  snapshots[day]=['Strong','Weak'].map((name,j)=>[name,0,0,0,0,0,['A','B','C'].map(s=>[s,50+(j?-i:i),0,0,0,0,0,0,0,12])]);
}
assert.deepEqual(emerging({daily_dates,snapshots},daily_dates.at(-1)[0]).rows.map(r=>[r.name,r.change]),[['Strong',3]]);
assert.equal(emerging({daily_dates,snapshots},daily_dates.at(-1)[0],s=>s!=='C').rows.length,0);


{
 const {indexChart}=require("./trinity_market_header");
 for(const [mid,gift,symbol] of [[false,false,"NSE:NIFTY"],[false,true,"NSEIX:NIFTY1!"],[true,false,"NSE:NIFTYMIDSML400"],[true,true,"NSE:NIFTYMIDSML400"]]){
   const web=indexChart(mid,gift,false),intent=indexChart(mid,gift,true);
   assert.equal(new URL(web).searchParams.get("symbol"),symbol);
   assert.equal(web.split("?")[0],"https://www.tradingview.com/chart/");
   assert.equal(intent.split("#")[0],web.replace("https:","intent:"));
   assert.ok(intent.includes("#Intent;scheme=https;package=com.tradingview.tradingviewapp;"));
   assert.equal(decodeURIComponent(intent.split("S.browser_fallback_url=")[1].split(";")[0]),web);
 }
 console.log("PASS: index card Android intents and matching TradingView web charts");
}

{
 const {bindCharts}=require("./trinity_market_header");
 const events={},urls=[],label={textContent:"NIFTY 50"};
 let editing=false;
 const card={dataset:{},style:{},setAttribute(){},closest:()=>editing,querySelector:()=>label,
   addEventListener(type,fn){assert.ok(!events[type]);events[type]=fn}};
 const doc={getElementById:id=>id==="tmCompactNifty"?card:null};
 for(let i=0;i<10;i++)bindCharts(doc,true,url=>urls.push(url));
 const event={key:"Enter",preventDefault(){}};
 events.click(event);
 label.textContent="GIFT NIFTY";
 events.keydown(event);
 label.textContent="NIFTY 50";
 events.click(event);
 editing=true;
 events.click(event);
 assert.deepEqual(urls.map(url=>decodeURIComponent(url.split("symbol=")[1].split("#")[0])),["NSE:NIFTY","NSEIX:NIFTY1!","NSE:NIFTY"]);
 console.log("PASS: tap, keyboard, session switch, repeated refresh and layout editing");
}
{
 const {watchSymbols,watchSwipe,watchPrice,chartUrl}=require("./trinity_market_header");
 assert.deepEqual(watchSymbols(["M&M","SBC","SBC","<tag>","INDEX:NIFTY50",null]),["M&M","SBC"]);
 assert.ok(watchSwipe(75,15));
 assert.ok(!watchSwipe(70,95)&&!watchSwipe(5,1)&&!watchSwipe(-80,0));
 const snapshot={price:125,quoteAt:new Date(now-181000).toISOString()};
 assert.equal(watchPrice({...snapshot,open:true},now),null);
 assert.equal(watchPrice(snapshot,now),snapshot);
 assert.equal(watchPrice({...snapshot,price:0},now),null);
 assert.equal(watchPrice(undefined,now),null);
 assert.equal(watchPrice(snapshot,now+8*86400000),null);
 const web=chartUrl("NSE:M&M",false);
 assert.equal(new URL(web).searchParams.get("symbol"),"NSE:M&M");
 assert.ok(chartUrl("NSE:M&M",true).includes(encodeURIComponent(web)));
 console.log("PASS: watchlist symbols, swipe direction, quote expiry and TradingView routing");
}
{
 const {watchOrder}=require("./trinity_market_header");
 const items=["MISS","LOSS","UP","FLAT","UP2","STALE","NONE"];
 const quotes=new Map([["LOSS",-1.5],["UP",2],["FLAT",0],["UP2",2],["STALE",9],["NONE",null]].map(([s,changePct])=>[s,{price:10,changePct,open:true,quoteAt:new Date(now-(s==="STALE"?181000:0)).toISOString()}]));
 assert.deepEqual(watchOrder(items,quotes,-1,now),["UP","UP2","FLAT","LOSS","MISS","STALE","NONE"]);
 assert.deepEqual(watchOrder(items,quotes,1,now),["LOSS","FLAT","UP","UP2","MISS","STALE","NONE"]);
 assert.deepEqual(watchOrder(items,quotes,0,now),["MISS","LOSS","UP","FLAT","UP2","STALE","NONE"]);
 console.log("PASS: both percent directions, ties, zero, missing, stale and original order");
}
{
 const {miniPath,dayPnl,swipePage,moved}=require("./trinity_market_header");
 const end=Date.parse("2026-12-21T15:29:00+05:30");
 const series=minuteBars=>miniPath({quoteAt:new Date(end).toISOString(),minuteBars});
 assert.equal(series([[end-86400000,100],[end,20],[end+60000,4]]),"");
 assert.equal(series([[end-60000,10],[end,20]]),"M1.0 29.0L79.0 3.0");
 assert.ok(series([[end-60000,10],[end,10]]).includes("16.0"));
 const days=["2026-12-18","2026-12-21","2026-12-22","2026-12-23","2026-12-24","2026-12-25"];
 const a={inception:days[0],transactions:[{date:"2026-12-15",type:"capital",amount:10000},{date:days[1],type:"deposit",amount:5000},{date:days[2],type:"withdraw",amount:4000}],
 marks:[10100,15050,11050,null,12000,12100].map((equity,i)=>({equity,date:days[i]})).filter(r=>r.equity!==null)};
 assert.deepEqual([...dayPnl(a,days)],[[days[0],100],[days[1],-50],[days[2],0],[days[5],100]]);
 assert.equal(dayPnl({...a,transactions:[]},days).size,0);
 assert.equal(dayPnl({...a,marks:a.marks.slice(1)},days).has(days[1]),false);
 assert.equal(swipePage("home",-110),1);assert.equal(swipePage("overview",-110),3);
 assert.equal(swipePage("performance",110),1);assert.equal(swipePage("breadth",110),0);
 assert.equal(swipePage("discover",110),null);
 const input=["A","B","C"];
 assert.deepEqual(moved(input,"A",2),["B","C","A"]);
 assert.deepEqual(moved(input,"C",0),["C","A","B"]);
 assert.deepEqual(input,["A","B","C"]);
 console.log("PASS: watchlist minute bars, daily cash-adjusted P&L, missing sessions, swipes and reorder");
}
{
 const {bookmarkPosition,movableTab}=require("./trinity_market_header");
 assert.deepEqual(bookmarkPosition(-5,900,390,800),{x:0,y:1});
 assert.deepEqual(bookmarkPosition(179,375,390,800),{x:.5,y:.5});
 const context={window:{innerWidth:390,innerHeight:800,trinityLedger:{preferenceKey:k=>"test."+k}},
  localStorage:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)},
  setTimeout:f=>{timer=f;return 1},clearTimeout:()=>{timer=null},module:{exports:{}}};
 let timer,opens=0,cancels=0;
 const store=new Map();
 require("node:vm").runInNewContext(require("node:fs").readFileSync(__dirname+"/trinity_market_header.js","utf8"),context);
 function createTab(){
   const tab={style:{},dataset:{},setPointerCapture(){},getBoundingClientRect:()=>({left:0,top:300})};
   context.module.exports.movableTab(tab,()=>opens++,()=>cancels++);
   return tab;
 }
 const t=createTab(),start={pointerId:1,isPrimary:true,button:0,clientX:10,clientY:310},end={...start,type:"pointerup"};
 t.onpointerdown(start);t.onpointerup(end);t.onclick({detail:1});assert.equal(opens,1);
 t.onpointerdown(start);timer();t.onpointermove({...start,clientX:189,clientY:385});t.onpointerup(end);t.onclick({detail:1});
 assert.equal(opens,1);assert.equal(cancels,1);
 assert.deepEqual(JSON.parse(store.get("test.SectorRS.bookmark.v1")),{x:.5,y:.5});
 assert.equal(createTab().style.left,t.style.left);
 const prev=t.style.left;t.onpointerdown(start);timer();t.onpointermove({...start,clientX:500});t.onpointercancel({...end,type:"pointercancel"});
 assert.equal(t.style.left,prev);
 console.log("PASS: bookmark tap, hold and drag, cancellation, bounds and saved position");
}
