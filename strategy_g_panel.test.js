const assert=require("node:assert/strict");
const {suggestions,signal,validate,empty}=require("./strategy_g_panel.js");
const data={date:"2026-12-08",ranked:[{symbol:"A",sector:"X"},{symbol:"B",sector:"X"},{symbol:"C",sector:"Y"},{symbol:"D",sector:"Z"},{symbol:"E",sector:"W"}],
prices:Object.fromEntries(["A","B","C","D","E"].map(s=>[s,{fresh:true,lastBreak:null}]))};
let s=empty();
assert.deepEqual(suggestions(s,data).map(r=>r.symbol),["A","C","D"]);
s.slots[0]={symbol:"A",sector:"X",bought:"2026-12-01"};
assert.deepEqual(suggestions(s,data).map(r=>r?.symbol||null),[null,"C","D"]);
data.prices.A.lastBreak="2026-12-05";
assert.equal(signal(s.slots[0],data,true).label,"SELL");
assert.equal(signal(s.slots[0],data,false).label,"WAIT");
s.slots[0].sellSignal="2026-12-05";data.prices.A.lastBreak=null;
assert.equal(signal(s.slots[0],data,true).label,"SELL");
s.sold.push({symbol:"A",date:data.date});s.slots[0]=null;
assert.deepEqual(suggestions(s,data).map(r=>r.symbol),["B","C","D"]);
data.prices.B.fresh=false;
assert.deepEqual(suggestions(s,data).map(r=>r.symbol),["C","D","E"]);
assert.throws(()=>validate({version:1,slots:[{},null,null],sold:[]}));
console.log("PASS: distinct sectors, held-slot preservation, sticky sell signal, manual replacement, stale price skip.");
