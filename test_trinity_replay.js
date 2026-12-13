// Exercise the actual dashboard callback with a simulated Phase 4 history swap.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const html = fs.readFileSync(__dirname+'/rs_leadership.html','utf8');
const block=html.slice(html.indexOf('if (!emergingMounted'),html.indexOf('hint.textContent = `Bar Replay'));
assert.match(block,/displayEmerging/);
const session='2026-12-11';
const context={
  data:{daily_dates:[[session]]}, stockEligibility:{allowed:()=>true},
  trinityMarketHeader:{displayEmerging(data,date,allowed,click){
    assert.equal(date,session);
    context.open=click;
    context.mounts++;
  }},
  mounts:0,mode:'weekly',selected:null,clicked:null,
  populateDates(date){context.selected=date},
  document:{
    querySelectorAll(){
      assert.equal(context.mode,'daily');
      assert.equal(context.selected,session);
      return ['Auto','Pharma'].map(name=>({
        querySelector:()=>({getAttribute:()=>name}),
        click(){context.clicked=name}
      }));
    },
    getElementById:()=>null
  }
};
vm.createContext(context);
vm.runInContext('const emergingSession=data.daily_dates.at(-1)?.[0];let emergingMounted=false;',context);
vm.runInContext(block,context);
context.data.snapshots={'2026-11-02':[]};
vm.runInContext(block,context);
assert.equal(context.mounts,1);
context.open('Pharma');
assert.equal(context.clicked,'Pharma');
