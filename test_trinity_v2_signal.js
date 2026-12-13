const assert=require('node:assert/strict'),{signal}=require('./trinity_v2_signal.js');
const days=['2026-12-15','2026-12-16','2026-12-17','2026-12-18','2026-12-21'];
let rows=[[days[0],100,99,95],[days[1],107.5,105,98],[days[2],103,105,99],[days[3],97,105,99],[days[4],110,105,99]];
const h={symbol:'A',bought:days[0]},data=(n)=>({date:days[n],sessions:days.slice(0,n+1),prices:{A:{fresh:true}},history:{A:rows.slice(0,n+1)}});
assert.equal(signal(h,data(0),true).ema,20);assert.equal(signal(h,data(2),true).ema,30);assert.equal(signal(h,data(2),true).label,'HOLD');assert.equal(signal(h,data(4),true).breakDate,days[3]);assert.equal(signal(h,data(4),false).label,'WAIT');
let bad=data(2);bad.history.A.splice(1,1);assert.equal(signal(h,bad,true).label,'WAIT');bad=data(2);bad.adjustedSymbols=['A'];assert.equal(signal(h,bad,true).label,'WAIT');
assert.equal(signal({...h,sellSignal:days[3],exitEma:30},data(4),true).label,'SELL');console.log('PASS: EMA20 → EMA30 at 7.5%, permanent switch, earliest break latch, missing/stale data guard.');
