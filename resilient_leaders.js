/* Resilient Leaders: strictly as-of, relative to falling benchmarks. */
const resilientLeaders = (() => {
  function scan(raw,date,cfg){
    const entry=raw.dates[date]?.[String(cfg.days)];
    if(!entry)return {rows:[],market:null,available:false};
    const [bench,encoded]=entry,market=bench[0],rows=[];
    const qualifies=(b,ret)=>b&&b[0]<0&&-b[0]>=cfg.fall&&ret-b[0]>=cfg.edge&&
      (cfg.benchEMA===0||!(b[1]&(cfg.benchEMA===10?1:2)));
    const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
    if(bytes.length%15)throw Error('Resilient data record size mismatch');
    const view=new DataView(bytes.buffer);
    for(let off=0;off<bytes.length;off+=15){
      const i=view.getUint16(off,true);if(!stockEligibility.allowed(raw.symbols[i]))continue;const ret=view.getFloat32(off+2,true),prior=view.getFloat32(off+6,true),mom=view.getFloat32(off+10,true),flags=view.getUint8(off+14);
      if(!Number.isFinite(ret)||!Number.isFinite(prior)||!Number.isFinite(mom)||prior<cfg.rs||mom<cfg.mom||ret< -cfg.maxLoss)continue;
      if(cfg.stockEMA!==0&&!(flags&(cfg.hold?(cfg.stockEMA===10?4:8):(cfg.stockEMA===10?1:2))))continue;
      const sector=bench[1+raw.sector_ids[i]];
      const m=qualifies(market,ret),s=qualifies(sector,ret);
      if(cfg.scope==='both'?!(m&&s):cfg.scope==='market'?!m:cfg.scope==='sector'?!s:!(m||s))continue;
      const edges=[];if(m&&cfg.scope!=='sector')edges.push(ret-market[0]);if(s&&cfg.scope!=='market')edges.push(ret-sector[0]);
      rows.push({symbol:raw.symbols[i],sector:raw.sectors[raw.sector_ids[i]],ret,prior,mom,flags,market,sectorBench:sector,edge:Math.min(...edges),match:m&&s?'Both':m?'Market':'Sector'});
    }
    rows.sort((a,b)=>b.edge-a.edge||b.prior-a.prior||a.symbol.localeCompare(b.symbol));
    return {rows,market,available:true};
  }
  function mount(){
    const hint=document.getElementById('hint');if(!hint)return;
    const toggle=document.createElement('button');toggle.className='primary';toggle.type='button';toggle.textContent='Resilient Leaders ▸';hint.before(toggle);
    const panel=document.createElement('section');panel.id='resilientPanel';panel.className='card';panel.hidden=true;panel.style.marginBottom='14px';
    panel.innerHTML='<div class="mini-hdr"><h3 style="font-size:16px">Resilient Leaders · Strength During Market Weakness</h3><button id="rlCopy" class="primary" style="margin-left:auto">Copy TV</button><button id="rlClose">Collapse</button></div><div class="mini-hdr"><label>Fall window <select id="rlDays"><option value="1">1 session</option><option value="3" selected>3 sessions</option><option value="5">5 sessions</option></select></label><label>Prior RS ≥ <select id="rlRS"><option value="50">50</option><option value="60">60</option><option value="70" selected>70</option><option value="80">80</option><option value="90">90</option></select></label><label>Prior 5D return rank ≥ <select id="rlMom"><option value="0">Any</option><option value="50">50</option><option value="60" selected>60</option><option value="70">70</option><option value="80">80</option></select></label><label>Benchmark <select id="rlScope"><option value="either">Market or sector</option><option value="both">Both</option><option value="market">Market only</option><option value="sector">Sector only</option></select></label><label>Benchmark fall ≥ <select id="rlFall"><option value="0.5">0.5%</option><option value="1" selected>1%</option><option value="2">2%</option><option value="3">3%</option><option value="5">5%</option></select></label><label>Benchmark below <select id="rlBench"><option value="0" selected>Any EMA</option><option value="10">10 EMA</option><option value="20">20 EMA</option></select></label><label>Stock holds <select id="rlEMA"><option value="10" selected>10 EMA</option><option value="20">20 EMA</option><option value="0">Any</option></select></label><label><input id="rlHold" type="checkbox" checked> Throughout window</label><label>Max stock fall <select id="rlLoss"><option value="0">0% (flat/up)</option><option value="1">1%</option><option value="2" selected>2%</option><option value="3">3%</option><option value="5">5%</option></select></label><label>Outperformance ≥ <select id="rlEdge"><option value="0.5">0.5 pp</option><option value="1" selected>1 pp</option><option value="2">2 pp</option><option value="3">3 pp</option></select></label></div><div id="rlInfo" class="sub" aria-live="polite"></div><div style="max-height:480px;overflow:auto"><table><thead><tr><th>#</th><th>Stock / Sector</th><th>Prior RS</th><th>Prior 5D rank</th><th>Stock Δ</th><th>Sector Δ</th><th>Market Δ</th><th>Edge (pp)</th><th>Stock EMA</th><th>Sector EMA</th><th>Match</th><th>Chart</th></tr></thead><tbody id="rlBody"></tbody></table></div><div class="sub" style="margin:10px 0 0">Prior RS is the average of five daily RS ranks ending before the decline begins; prior 5D rank measures price momentum at that same baseline. Market and sector are equal-weight compounded indices of the cached universe, not Nifty. EMA holding uses daily closes, not intraday lows. Outperformance is measured in percentage points against the qualifying weaker benchmark; if both qualify, use the smaller edge. Historical comparisons are as-of the selected replay date. This is a screening rule, not a backtested trade result.</div>';
    document.getElementById('actionBar').after(panel);
    const el=id=>document.getElementById(id),pct=v=>Number.isFinite(v)?(v>0?'+':'')+v.toFixed(2)+'%':'—';
    const ema=b=>!b?'—':(b[1]&1)?'Above 10E':(b[1]&2)?'Above 20E':'Below both';
    let visible=[];
    const add=(tr,v,cls)=>{const td=tr.insertCell();td.textContent=v;if(cls)td.className=cls;return td;};
    function render(){
      const raw=window.RESILIENT_DATA,date=el('dateSelect').value,body=el('rlBody');body.replaceChildren();visible=[];
      if(!raw||raw.version!==1){el('rlInfo').textContent='Generate cached resilience data: python resilient_leaders.py';el('rlCopy').textContent='Copy TV (0)';return;}
      const cfg={days:+el('rlDays').value,rs:+el('rlRS').value,mom:+el('rlMom').value,scope:el('rlScope').value,fall:+el('rlFall').value,benchEMA:+el('rlBench').value,stockEMA:+el('rlEMA').value,hold:el('rlHold').checked,maxLoss:+el('rlLoss').value,edge:+el('rlEdge').value};
      let result;
      try{result=scan(raw,date,cfg);}catch(e){el('rlInfo').textContent='Resilience data error: '+e.message;return;}
      visible=result.rows;
      el('rlInfo').textContent=date+' · '+cfg.days+' session decline window · Market '+pct(result.market?.[0])+' · '+ema(result.market)+' · '+visible.length+' matches'+(!result.available?' · No cached resilience data for this date':'');
      el('rlCopy').textContent='Copy TV ('+visible.length+')';
      visible.forEach((r,i)=>{
        const tr=body.insertRow();add(tr,i+1);const td=tr.insertCell(),name=document.createElement('strong');name.textContent=r.symbol;td.append(name);
        const sub=document.createElement('div');sub.className='sub';sub.style.margin='2px 0';sub.textContent=r.sector;td.append(sub);
        if(typeof rsiMiniChart==='function')td.insertAdjacentHTML('beforeend',rsiMiniChart(r.symbol,date));
        add(tr,r.prior.toFixed(1));add(tr,r.mom.toFixed(1));add(tr,pct(r.ret),r.ret>=0?'up':'dn');add(tr,pct(r.sectorBench?.[0]),r.sectorBench?.[0]<0?'dn':'');add(tr,pct(r.market?.[0]),r.market?.[0]<0?'dn':'');add(tr,'+'+r.edge.toFixed(2),'up');
        add(tr,(r.flags&4)?'Held 10E':(r.flags&8)?'Held 20E':(r.flags&1)?'Above 10E':(r.flags&2)?'Above 20E':'Below both');add(tr,ema(r.sectorBench));add(tr,r.match);
        const link=document.createElement('a');link.className='tv-btn';link.textContent='TV ↗';link.target='_blank';link.rel='noopener noreferrer';link.href='https://www.tradingview.com/chart/?symbol='+encodeURIComponent('NSE:'+r.symbol);add(tr,'').append(link);
      });
      if(!visible.length){const td=body.insertRow().insertCell();td.colSpan=12;td.textContent=result.available?'No matches. Try a different fall window, less strict prior strength or a smaller benchmark decline.':'Choose a date available in the cached data.';}
    }
    function setOpen(open){panel.hidden=!open;toggle.textContent=open?'Resilient Leaders ▾':'Resilient Leaders ▸';toggle.setAttribute('aria-expanded',String(open));if(open)render();}
    toggle.setAttribute('aria-controls',panel.id);toggle.setAttribute('aria-expanded','false');toggle.onclick=()=>setOpen(panel.hidden);el('rlClose').onclick=()=>setOpen(false);
    ['rlDays','rlRS','rlMom','rlScope','rlFall','rlBench','rlEMA','rlHold','rlLoss','rlEdge'].forEach(id=>el(id).onchange=render);
    el('rlCopy').onclick=async()=>{const txt=visible.map(r=>'NSE:'+r.symbol).join(',');if(!txt)return;try{await navigator.clipboard.writeText(txt);el('rlCopy').textContent='Copied '+visible.length;}catch(_){window.prompt('Copy TradingView symbols',txt);}};
    const prev=renderDate;renderDate=function(...args){const out=prev.apply(this,args);if(!panel.hidden)render();return out;};
  }
  document.addEventListener('DOMContentLoaded',mount);
  return {scan};
})();
