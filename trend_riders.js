/* 10 EMA Trend Riders: replay-safe, globally eligible stocks only. */
const trendRiders = (() => {
  function scan(raw,date,cfg,rs){
    if(typeof stockEligibility==='undefined'||typeof stockEligibility.allowed!=='function')throw Error('Global eligibility script missing or outdated. Pull latest files and hard-refresh.');
    const encoded=raw.dates[date],wi=raw.windows.indexOf(cfg.days);
    if(typeof encoded!=='string'||wi<0)return {rows:[],available:false};
    const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
    if(bytes.length%26)throw Error('Trend data record size mismatch');
    const v=new DataView(bytes.buffer),rows=[];let eligible=0;
    for(let off=0;off<bytes.length;off+=26){
      const i=v.getUint16(off,true),symbol=raw.symbols[i];
      if(!symbol||!stockEligibility.allowed(symbol))continue;
      eligible++;
      const p=v.getFloat32(off+2,true),e10=v.getFloat32(off+6,true),e20=v.getFloat32(off+10,true);
      if(![p,e10,e20].every(x=>Number.isFinite(x)&&x>0)||p<e10||p<e20)continue;
      if(cfg.stack&&e10<=e20)continue;
      const m=off+14+4*wi,held=v.getUint8(m),breaks=v.getUint8(m+1),longest=v.getUint8(m+2),held20=v.getUint8(m+3);
      if(held>cfg.days||held20>cfg.days||breaks>cfg.days||longest>4)continue;
      const pct=held/cfg.days*100,stop=(p-e20)/p*100,rank=rs.get(symbol);
      if(pct<cfg.hold||breaks>cfg.breaks||longest>cfg.recover||(cfg.all20&&held20!==cfg.days)||stop>cfg.maxStop)continue;
      if(cfg.minRS>0&&(!Number.isFinite(rank)||rank<cfg.minRS))continue;
      rows.push({symbol,sector:raw.sectors[i],p,e10,e20,held,pct,breaks,longest,held20,stop,rs:rank});
    }
    rows.sort((a,b)=>cfg.sort==='stop'?a.stop-b.stop||b.pct-a.pct:
      cfg.sort==='rs'?(b.rs??-1)-(a.rs??-1)||b.pct-a.pct:
      b.pct-a.pct||a.breaks-b.breaks||a.longest-b.longest||(b.rs??-1)-(a.rs??-1)||a.stop-b.stop);
    return {rows,available:true,eligible,total:bytes.length/26};
  }
  function mount(){
    const hint=document.getElementById('hint');if(!hint)return;
    const toggle=document.createElement('button');toggle.type='button';toggle.className='primary';toggle.textContent='10 EMA Riders ▸';hint.before(toggle);
    const panel=document.createElement('section');panel.id='trendRidersPanel';panel.className='card';panel.hidden=true;panel.style.marginBottom='14px';
    panel.innerHTML='<div class="mini-hdr"><h3 style="font-size:16px">10 EMA Trend Riders · Hold &amp; Reclaim</h3><button id="trCopy" class="primary" style="margin-left:auto">Copy TV</button><button id="trClose">Collapse</button></div><div class="mini-hdr"><label>History <select id="trDays"><option value="20" selected>20 sessions</option><option value="40">40 sessions</option><option value="60">60 sessions</option></select></label><label>10 EMA hold ≥ <select id="trHold"><option value="80">80%</option><option value="90" selected>90%</option><option value="95">95%</option><option value="100">100%</option></select></label><label>Max breaks <select id="trBreaks"><option value="0">0</option><option value="1">1</option><option value="2" selected>2</option><option value="3">3</option><option value="5">5</option></select></label><label>Reclaim within <select id="trRecover"><option value="0">No breaks</option><option value="1" selected>1 session</option><option value="2">2 sessions</option><option value="3">3 sessions</option></select></label><label><input type="checkbox" id="trStack" checked> EMA10 &gt; EMA20</label><label><input type="checkbox" id="trAll20" checked> Held 20 EMA throughout</label><label>Min RS <select id="trRS"><option value="0">All</option><option value="60">60</option><option value="70" selected>70</option><option value="80">80</option><option value="90">90</option></select></label><label>Max distance to 20 EMA <select id="trStop"><option value="3">3%</option><option value="5">5%</option><option value="8" selected>8%</option><option value="10">10%</option><option value="100">Any</option></select></label><label>Rank by <select id="trSort"><option value="hold">Consistency</option><option value="stop">Nearest 20 EMA</option><option value="rs">RS rank</option></select></label></div><div id="trInfo" class="sub" aria-live="polite"></div><div style="max-height:500px;overflow:auto"><table><thead><tr><th>#</th><th>Stock / RSI</th><th>RS</th><th>Price</th><th>10 EMA hold</th><th>Breaks</th><th>Longest break</th><th>10 EMA</th><th>20 EMA reference</th><th>Distance %</th><th>20 EMA hold</th><th>Chart</th></tr></thead><tbody id="trBody"></tbody></table></div><div class="sub" style="margin:10px 0 0">All matches currently close at or above both EMAs. A break is a consecutive episode of closes below EMA10; one-session recovery means one below-EMA close followed by a close at/above it. History includes the selected date. 20 EMA reference is a moving, daily-close-based reference, not a guaranteed stop execution price. Missing observations excluded. Cached daily prices may be provisional; global eligibility applies.</div>';
    document.getElementById('actionBar').after(panel);
    const el=id=>document.getElementById(id);let visible=[];
    const add=(tr,v,cls)=>{const td=tr.insertCell();td.textContent=v;if(cls)td.className=cls;return td;};
    const money=x=>'₹'+x.toFixed(2);
    function render(){
      const raw=window.TREND_RIDERS_DATA,date=el('dateSelect').value,body=el('trBody');body.replaceChildren();visible=[];
      el('trCopy').textContent='Copy TV (0)';
      if(!raw||raw.version!==1){el('trInfo').textContent='Generate cache-only trend data: python trend_riders.py';return;}
      const cfg={days:+el('trDays').value,hold:+el('trHold').value,breaks:+el('trBreaks').value,recover:+el('trRecover').value,stack:el('trStack').checked,all20:el('trAll20').checked,minRS:+el('trRS').value,maxStop:+el('trStop').value,sort:el('trSort').value};
      const rs=new Map((window.RS_DATA?.snapshots?.[date]||[]).flatMap(sec=>(sec[6]||[]).map(st=>[st[0],st[1]])));
      let result;
      try{result=scan(raw,date,cfg,rs);}catch(e){el('trInfo').textContent='Trend data error: '+e.message;return;}
      visible=result.rows;
      el('trInfo').textContent=date+' · '+visible.length+' matches · '+cfg.days+' trading sessions'+(result.available?' · '+result.eligible+'/'+result.total+' candidates pass global eligibility':' · No data for selected date')+(result.available&&result.eligible===0?' · '+stockEligibility.description():'');
      el('trCopy').textContent='Copy TV ('+visible.length+')';
      visible.forEach((r,i)=>{
        const tr=body.insertRow();add(tr,i+1);const td=tr.insertCell(),name=document.createElement('strong');name.textContent=r.symbol;td.append(name);
        const sub=document.createElement('div');sub.className='sub';sub.style.margin='2px 0';sub.textContent=r.sector;td.append(sub);td.insertAdjacentHTML('beforeend',rsiMiniChart(r.symbol,date));
        add(tr,Number.isFinite(r.rs)?r.rs.toFixed(1):'—');add(tr,money(r.p));add(tr,r.held+'/'+cfg.days+' · '+r.pct.toFixed(0)+'%','up');add(tr,r.breaks);add(tr,r.longest===4?'4+':r.longest);add(tr,money(r.e10));add(tr,money(r.e20));add(tr,r.stop.toFixed(2)+'%');add(tr,r.held20+'/'+cfg.days);
        const tv=document.createElement('a');tv.className='tv-btn';tv.textContent='TV ↗';tv.target='_blank';tv.rel='noopener noreferrer';tv.href='https://www.tradingview.com/chart/?symbol='+encodeURIComponent('NSE:'+r.symbol);add(tr,'').append(tv);
      });
      if(!visible.length){const td=body.insertRow().insertCell();td.colSpan=12;td.textContent=result.available?(result.eligible===0?'No candidates pass the global eligibility filter. Check Global Eligibility above.':'No stocks meet the selected trend rules. Try reducing minimum RS, hold %, or widening the stop distance.'):'Choose a cached replay date.';}
    }
    function setOpen(open){panel.hidden=!open;toggle.textContent=open?'10 EMA Riders ▾':'10 EMA Riders ▸';toggle.setAttribute('aria-expanded',String(open));if(open)render();}
    toggle.setAttribute('aria-controls',panel.id);toggle.setAttribute('aria-expanded','false');toggle.onclick=()=>setOpen(panel.hidden);el('trClose').onclick=()=>setOpen(false);
    ['trDays','trHold','trBreaks','trRecover','trStack','trAll20','trRS','trStop','trSort'].forEach(id=>el(id).onchange=render);
    el('trCopy').onclick=async()=>{const txt=visible.map(r=>'NSE:'+r.symbol).join(',');if(!txt)return;try{await navigator.clipboard.writeText(txt);el('trCopy').textContent='Copied '+visible.length;}catch(_){window.prompt('Copy TradingView symbols',txt);}};
    const prev=renderDate;renderDate=function(...args){const out=prev.apply(this,args);if(!panel.hidden)render();return out;};
  }
  document.addEventListener('DOMContentLoaded',mount);
  return {scan};
})();
