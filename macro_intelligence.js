/* Macro context from prior dated global bars only. Rule-based, not a forecast. */
const macroIntelligence=(()=>{
  const names={usdInr:'USD/INR',gold:'Gold',silver:'Silver',copper:'Copper',brent:'Brent crude',vix:'US VIX',sp500:'S&P 500',dollar:'Dollar index'};
  function snapshot(date,raw=window.MACRO_DATA){
    const result={};
    for(const [k,name] of Object.entries(names)){
      const rows=raw?.series?.[k]?.rows||[];
      let lo=0,hi=rows.length;
      while(lo<hi){const m=(lo+hi)>>1;if(rows[m][0]<date)lo=m+1;else hi=m;}
      const row=rows[lo-1];
      if(!row||!Number.isFinite(row[2])||!Number.isFinite(row[3])||(Date.parse(date)-Date.parse(row[0]))/86400000>7)continue;
      result[k]={name,date:row[0],value:row[1],r5:row[2],r20:row[3]};
    }
    return result;
  }
  // Sector exposures are hypotheses, not company-specific revenue/hedge data.
  const rules=[
    ['usdInr',['Information Technology','Pharmaceuticals','Textiles & Apparel','Specialty Chemicals'],1,1,'INR weakness may favor USD earners; export share and hedging matter'],
    ['usdInr',['Oil & Gas','Refineries & Lubricants','Paints','Airlines'],-1,1,'INR weakness may raise imported input costs'],
    ['copper',['Metals & Mining','Iron & Steel Products'],1,3,'Copper strength is a proxy for industrial-metal demand, not every metal'],
    ['copper',['Cables & Wires','Electrical Equipment'],-1,3,'Copper input costs may pressure margins; pass-through matters'],
    ['gold',['Jewellery & Watches'],0,3,'Gold moves can alter inventory values, demand and working capital; direction is mixed'],
    ['silver',['Jewellery & Watches'],0,4,'Silver move is context only; exposure varies'],
    ['gold',['NBFC'],0,3,'Gold-backed lenders may benefit from collateral values, but NBFC exposure varies'],
    ['brent',['Oil & Gas'],0,4,'Upstream producers and downstream importers have different crude exposure'],
    ['brent',['Paints','Tyres & Rubber','Specialty Chemicals','Commodity Chemicals','Airlines'],-1,4,'Higher crude can pressure feedstock/fuel costs; pricing power matters'],
    ['vix',['Capital Markets','Financial Services','NBFC','Private Banks','PSU Banks'],-1,10,'Rising US volatility may signal risk aversion; domestic conditions can differ'],
    ['sp500',['Information Technology','Business Services'],1,3,'US equity momentum is a risk/demand proxy, not an earnings forecast']
  ];
  function sector(sectorName,snap){
    const evidence=[];
    for(const [key,sectors,sign,scale,reason] of rules){
      if(!sectors.includes(sectorName)||!snap[key])continue;
      const d=snap[key],move=.6*d.r5+.4*d.r20;
      const points=sign*Math.max(-1,Math.min(1,move/scale))*2.5;
      evidence.push({...d,points,reason});
    }
    const score=Math.max(-5,Math.min(5,evidence.reduce((a,b)=>a+b.points,0)));
    return {score,evidence};
  }
  function signed(n){return (n>0?'+':'')+n.toFixed(2)+'%';}
  function render(host,snap,sectors){
    host.replaceChildren();
    const make=(tag,t)=>{const n=document.createElement(tag);n.textContent=t;return n;};
    host.append(make('h3','Macro sector intelligence · prior available global close'));
    const strip=document.createElement('div');strip.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:6px;margin:7px 0';
    for(const [k,name] of Object.entries(names)){
      const d=snap[k],box=document.createElement('div');box.style.cssText='padding:7px;border:1px solid #30363d;border-radius:6px;background:#0d1117';
      box.append(make('div',name));const b=make('strong',d?d.value.toLocaleString('en-IN',{maximumFractionDigits:2}):'Unavailable');box.append(b);
      const sub=make('div',d?'5D '+signed(d.r5)+' · 20D '+signed(d.r20):'No fresh prior data');sub.className='sub';box.append(sub);if(d){const date=make('div',d.date);date.className='sub';box.append(date);}strip.append(box);
    }
    host.append(strip);
    const rows=[...new Set(sectors)].map(s=>({s,...sector(s,snap)})).filter(x=>x.evidence.length).sort((a,b)=>b.score-a.score);
    const line=make('div',rows.length?'Potential tailwinds: '+(rows.filter(x=>x.score>.25).slice(0,4).map(x=>x.s+' ('+x.score.toFixed(1)+')').join(' · ')||'none')+' | Headwinds: '+(rows.filter(x=>x.score<-.25).slice(-4).map(x=>x.s+' ('+x.score.toFixed(1)+')').join(' · ')||'none'):'Macro data missing: run macro_data.py. No ranking adjustment.');line.className='sub';host.append(line);
    const note=make('div','Hypothesis only · ±5 ranking points maximum; no override of RS, entry or risk gates. Global data use dates strictly before replay date; stale >7 days ignored.');note.className='sub';host.append(note);
  }
  return {snapshot,sector,render,signed};
})();
