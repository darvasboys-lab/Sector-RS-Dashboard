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

// Strategy Health uses complete round trips, including all fills and fees.
{
  const {strategyHealth}=require('./trinity_v2_free_quotes');
  const buy=(quantity,price,fees=0,symbol='A')=>({type:'buy',symbol,quantity,price,fees});
  const sell=(quantity,realized,symbol='A')=>({type:'sell',symbol,quantity,realized});
  const transactions=[buy(1,4900,100),buy(1,5000),sell(1,400),buy(1,5000,0,'B')];
  const a={transactions};
  assert.equal(strategyHealth(a).n,0);
  assert.equal(strategyHealth(a).expectancy,null);
  transactions.push(sell(1,600));
  assert.equal(strategyHealth(a).factor,null);
  assert.equal(strategyHealth(a).avgWin,10);
  transactions.push(sell(1,-200,'B'),buy(1,5000),sell(1,0));
  const dates=[10,11,14,15,16].map(n=>'2026-12-'+n);
  const raw={source:'NSE Indices historical price index',indices:{midsmall400:{
    name:'NIFTY MIDSMALLCAP 400',rows:dates.map(d=>[d,0,0,0,100])}}};
  a.inception=dates[1];a.marks=[{date:dates[4]}];
  a.performance={drawdown:-5,curve:[{date:dates[1],index:101},{date:dates[3],index:104},{date:dates[4],index:98.8}]};
  const h=strategyHealth(a,raw,dates);
  assert.deepEqual([h.n,h.wins,h.losses,h.flat],[3,1,1,1]);
  assert.equal(h.winRate,100/3);
  assert.deepEqual([h.avgWin,h.avgLoss,h.expectancy,h.factor,h.drawdown],[10,-4,2,5,-5]);
  assert.deepEqual([h.beats,h.days,h.beatRate],[1,2,50]);
  assert.equal(strategyHealth(a,null,dates).beatRate,null);
  assert.equal(strategyHealth(a).n,3);
  console.log('PASS: Home Strategy Health, fees, partial exits, re-entry, flat trade, missing sessions and empty history');
}

{
 const {giftHours,giftDisplay}=require('./trinity_v2_free_quotes');
 const at=t=>Date.parse('2026-12-21T'+t+':00+05:30');
 assert.equal(giftHours(at('09:14'),false,0),true);
 assert.equal(giftHours(at('09:15'),false,at('09:14')),false);
 assert.equal(giftHours(at('12:00'),true,at('11:59')),false);
 assert.equal(giftHours(at('12:00'),false,at('11:59')),true);
 assert.equal(giftHours(at('15:29'),true,at('15:29')),false);
 assert.equal(giftHours(at('15:30'),true,at('15:29')),true);
 assert.equal(giftHours(at('00:01'),false,0),true);
 const f={price:25588,changePct:0.02,source:'giftnifty.org',quoteAt:new Date(at('22:44')).toISOString(),samples:[[at('22:44'),0.02]]};
 assert.equal(giftDisplay(f,at('22:45')).stamp,'Last · 22:44');
 assert.equal(giftDisplay(f,at('22:50')).samples.length,0);
 assert.equal(giftDisplay(f,at('22:43')),null);
 assert.equal(giftDisplay({...f,source:'Yahoo Finance'},at('22:45')),null);
 assert.equal(giftDisplay(f,at('22:44')+5*86400000),null);
 console.log('PASS: GIFT Nifty card, session boundaries and quote age');
}
