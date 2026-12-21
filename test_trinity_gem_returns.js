const assert=require("node:assert/strict");
const {dailyMark,basketMark}=require("./trinity_v2_strategy_g_panel.js");
const t=Date.parse("2026-12-15T08:00:00Z"),q={price:102,quoteAt:new Date(t).toISOString()},p={fresh:true,close:100,changePct:1};
const a=dailyMark(p,q,"2026-12-14",true,t);
assert.ok(Math.abs(a.pct-2)<1e-9);
assert.equal(dailyMark(p,q,"2026-12-14",true,t+181000),null);
assert.equal(dailyMark(p,q,"2026-12-15",true,t),null);
assert.ok(Math.abs(dailyMark(p,q,"2026-12-15",false,t).pct-1)<1e-9);
assert.equal(basketMark([{mark:a},{mark:null}],false).pct,null);
const b={...a,pct:-1,prior:200};
assert.ok(Math.abs(basketMark([{mark:a,quantity:4},{mark:b,quantity:1}],true).pct-1)<1e-9);
assert.equal(basketMark([{mark:a,quantity:4},{mark:b}],true).weighted,false);
assert.equal(basketMark([{mark:a},{mark:{...b,session:"2026-12-14"}}],false).pct,null);

// Regression: 11 Dec inception, first paired mark 16 Dec, last close 21 Dec.
{
  const {accountHistory,gemPlot}=require('./trinity_v2_free_quotes');
  const date=n=>'2026-12-'+n;
  const dates=[10,11,14,15,16,17,18,21].map(date);
  const raw={source:'NSE Indices historical price index',indices:{midsmall400:{
    name:'NIFTY MIDSMALLCAP 400',rows:dates.map(d=>[d,0,0,0,d===date(21)?99.11:100])}}};
  const read=days=>accountHistory({inception:date(11),marks:[{date:date(21)}],
    performance:{curve:days.map(n=>({date:date(n),index:n===21?104.56:103}))}},raw,dates,'VS');
  const h=read([16,17,18,21]),{svg,Y}=gemPlot(h);
  assert.equal(h.value.toFixed(2),'4.56');
  assert.equal(h.benchmarkValue.toFixed(2),'-0.89');
  assert.equal(h.portfolio.length,5);
  const links=svg.match(/<path data-opening="true"[^>]+>/g)||[];
  assert.equal(links.length,2);
  for(const [i,rows] of [h.benchmark,h.portfolio].entries()){
    assert.ok(links[i].includes('d="M8 '+Y(0)+' L'));
    const x=8+584*(rows[1][0]-rows[0][0])/(rows.at(-1)[0]-rows[0][0]);
    assert.ok(links[i].includes(' L'+x+' '+Y(rows[1][1])+'"'));
  }
  assert.ok(!gemPlot(read([11,14,15,16,17,18,21])).svg.includes('data-opening'));
  const later=gemPlot(read([11,16,17,18,21])).svg;
  assert.ok(!later.includes('data-opening'));
  assert.match(later,/L[\d.]+ [\d.]+ M[\d.]+/);
}
