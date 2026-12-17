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
