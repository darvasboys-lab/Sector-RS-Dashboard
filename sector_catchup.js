/* Sector Catch-Up Radar — current quality and separate observed hit rates. */
const sectorCatchup=(()=>{
  function evidenceScore(r){
    const [market,sector,stock]=r.history||[];
    if(!market||market[0]<30)return null;
    // Shrink non-overlapping evidence toward broad observed history.
    // This is a descriptive ranking adjustment, not a fitted probability.
    const [mn,mw]=market,[sn,sw]=sector||[0,0],[tn,tw]=stock||[0,0];
    const otherN=mn-sn,otherW=mw-sw;
    const baseline=otherN>=20?otherW/otherN:mw/mn;
    const sectorN=sn-tn,sectorW=sw-tw;
    const sectorRate=(sectorW+30*baseline)/(sectorN+30);
    const stockRate=(tw+15*sectorRate)/(tn+15);
    return 100*stockRate;
  }
  function priority(r){
    const ev=evidenceScore(r);
    return .75*r.score+.25*(ev===null?50:ev);
  }
  function rank(rows,cfg){
    const allowed=cfg.allowed||(()=>true);
    const list=rows.filter(r=>allowed(r.symbol)&&r.score>=cfg.score&&r.rs>=cfg.rs&&r.moved>=cfg.moved&&(!cfg.sector||r.sector===cfg.sector));
    return list.sort((a,b)=>priority(b)-priority(a)||b.score-a.score||b.rs-a.rs||a.symbol.localeCompare(b.symbol));
  }
  function observed(h,min=10){
    if(!Array.isArray(h)||h[0]<min)return {label:h?.[0]?h[0]+' setups · small sample':'No prior sample',rate:null};
    return {label:(100*h[1]/h[0]).toFixed(1)+'% · '+h[1]+'/'+h[0],rate:100*h[1]/h[0]};
  }
  function mount(){
    const el=id=>document.getElementById(id);
    const bar=el('actionBar'),hint=el('hint');if(!bar||!hint)return;
    const toggle=document.createElement('button');toggle.type='button';toggle.className='primary';toggle.textContent='Sector Catch-Up ▾';hint.before(toggle);
    const panel=document.createElement('section');panel.className='card';panel.id='sectorCatchupPanel';panel.style.marginBottom='14px';
    panel.innerHTML='<div class="mini-hdr"><h3 style="font-size:16px">Sector Catch-Up Radar · Early Rotation</h3><button id="scCopy" class="primary" style="margin-left:auto">Copy TV</button><button id="scClose">Collapse</button></div><div class="mini-hdr"><label>Min quality <select id="scScore"><option value="0">All</option><option value="55" selected>55</option><option>65</option><option>75</option></select></label><label>Min RS <select id="scRS"><option value="55" selected>55</option><option>65</option><option>75</option><option>85</option></select></label><label>Peers already moved ≥ <select id="scPeers"><option selected>2</option><option>3</option><option>4</option><option>5</option></select></label><label>Sector <select id="scSector"><option value="">All sectors</option></select></label></div><div class="sub" id="scInfo" aria-live="polite"></div><div style="overflow:auto;max-height:510px"><table><thead><tr><th>#</th><th>Stock / sector / RSI</th><th>Priority /100</th><th>Quality /100</th><th>RS</th><th>Peers moved</th><th>Peers above 20E</th><th>Peer 5D*</th><th>Stock 5D</th><th>Lag pp</th><th>Sector RS*</th><th>vs 20E</th><th>Bullish intent</th><th>Stock history</th><th>Sector history</th><th>Market history</th><th>Signal high / low</th><th>Chart</th></tr></thead><tbody id="scBody"></tbody></table></div><div class="sub">* Peer 5D and moved count use yesterday’s completed 5-session returns (≥3% and above 20 EMA); sector RS is today’s mean peer RS. Candidate excluded from peer metrics. Priority combines 75% rule-based quality with 25% historical evidence shrunk toward broader peers; neutral evidence if fewer than 30 market observations. Neither score is probability. Historical success: next-close reference entry, +5% close before −3% close within following 10 sessions; last 252 mature signal sessions, same breadth regime, 10-session stock cooldown. No transaction costs or actual fills modeled. Current eligibility and cached data apply to history (selection bias); small samples are not predictive. Signal high/low are reference levels only.</div>';
    bar.after(panel);
    let visible=[];
    const money=n=>'₹'+n.toFixed(2),pct=n=>(n>=0?'+':'')+n.toFixed(2)+'%';
    const add=(r,t)=>{const td=r.insertCell();td.textContent=t;return td;};
    function render(){
      const raw=window.SECTOR_CATCHUP_DATA,date=el('dateSelect').value,body=el('scBody'),info=el('scInfo');
      body.replaceChildren();visible=[];el('scCopy').textContent='Copy TV (0)';
      if(!raw||raw.version!==1){info.textContent='Generate Sector Catch-Up data: python sector_catchup.py';return;}
      if(raw.asof!==window.ELIGIBILITY_DATA?.asof||raw.eligible.length!==Object.keys(window.ELIGIBILITY_DATA?.items||{}).filter(s=>stockEligibility.allowed(s)).length||!raw.eligible.every(s=>stockEligibility.allowed(s))||raw.latest!==window.RS_DATA?.price_meta?.latest_cache_date){info.textContent='Catch-up data and eligibility/price cache differ. Rerun sector_catchup.py.';return;}
      const snap=raw.dates[date];if(!snap){info.textContent='No radar history for '+date;return;}
      const select=el('scSector'),prior=select.value;
      select.replaceChildren(new Option('All sectors',''),...[...new Set(snap.rows.map(r=>r.sector))].sort().map(s=>new Option(s,s)));
      if([...select.options].some(o=>o.value===prior))select.value=prior;
      visible=rank(snap.rows,{score:+el('scScore').value,rs:+el('scRS').value,moved:+el('scPeers').value,sector:select.value,allowed:s=>stockEligibility.allowed(s)});
      info.textContent=date+' · '+snap.regime+' breadth · '+visible.length+' candidates · historical success is descriptive, not a forecast';
      el('scCopy').textContent='Copy TV ('+visible.length+')';
      for(const [i,r] of visible.entries()){
        const tr=body.insertRow();add(tr,i+1);const td=tr.insertCell(),name=document.createElement('strong');name.textContent=r.symbol;td.append(name);
        const sub=document.createElement('div');sub.className='sub';sub.textContent=r.sector;td.append(sub);td.insertAdjacentHTML('beforeend',rsiMiniChart(r.symbol,date));
        const p=add(tr,priority(r).toFixed(1));p.style.fontWeight='bold';p.title='75% setup quality + 25% smoothed historical evidence (neutral 50 if insufficient sample)';
        const q=add(tr,r.score.toFixed(1));q.style.color=typeof breadthHealthColor==='function'?breadthHealthColor(r.score):'#3fb950';q.style.fontWeight='bold';
        add(tr,r.rs.toFixed(1));const peer=add(tr,r.moved+'/'+r.peers);const details=document.createElement('details'),sum=document.createElement('summary');sum.textContent='Leaders';details.append(sum);for(const [s,v] of r.leaders){const d=document.createElement('div');d.textContent=s+' '+pct(v);details.append(d);}peer.append(details);
        add(tr,r.health.toFixed(1)+'%');add(tr,pct(r.peer5));add(tr,pct(r.stock5));add(tr,r.gap.toFixed(2));add(tr,r.sectorRS.toFixed(1));add(tr,pct(r.distance));add(tr,r.tags.join(' · '));
        for(const [k,min] of [[2,10],[1,20],[0,30]]){const h=observed(r.history[k],min),c=add(tr,h.label);c.title='Observed success, not a predicted probability';}
        add(tr,money(r.trigger)+' / '+money(r.low));
        const a=document.createElement('a');a.className='tv-btn';a.target='_blank';a.rel='noopener noreferrer';a.textContent='TV ↗';a.href='https://www.tradingview.com/chart/?symbol='+encodeURIComponent('NSE:'+r.symbol);tr.insertCell().append(a);
      }
      if(!visible.length){const td=body.insertRow().insertCell();td.colSpan=18;td.textContent='No qualified catch-up setups at this date. Reduce quality threshold or wait for sector participation and bullish confirmation.';}
    }
    function open(v){panel.hidden=!v;toggle.textContent=v?'Sector Catch-Up ▾':'Sector Catch-Up ▸';if(v)render();}
    toggle.onclick=()=>open(panel.hidden);el('scClose').onclick=()=>open(false);
    ['scScore','scRS','scPeers','scSector'].forEach(id=>el(id).onchange=render);
    el('scCopy').onclick=async()=>{const list=visible.map(r=>'NSE:'+r.symbol).join(',');if(!list)return;try{await navigator.clipboard.writeText(list);}catch(_){window.prompt('Copy TradingView symbols',list);}};
    const prev=renderDate;renderDate=function(...args){const out=prev.apply(this,args);if(!panel.hidden)render();return out;};render();
  }
  document.addEventListener('DOMContentLoaded',mount);
  return {rank,observed,evidenceScore,priority};
})();
