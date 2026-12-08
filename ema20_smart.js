
/* Historical daily 20EMA cross scanner. As-of filtering prevents replay lookahead. */
const ema20Smart = (() => {
  function stats(events, asof, window, wi, target) {
    const past=events.filter(e=>e[0]<asof);
    const done=past.filter(e=>e[0]+window<=asof && Number.isFinite(e[wi+1]));
    const pending=past.filter(e=>e[0]+window>asof).length;
    const wins=done.filter(e=>e[wi+1]>=target).length;
    const values=done.map(e=>e[wi+1]).sort((a,b)=>a-b);
    const n=values.length;
    return {total:past.length,n,wins,pending,missing:past.length-n-pending,
      rate:n?100*wins/n:null,
      median:n?(values[Math.floor((n-1)/2)]+values[Math.floor(n/2)])/2:null,
      best:n?values[n-1]:null,done};
  }
  function scan(raw,asof,window,target,min,sort) {
    const wi=raw.windows.indexOf(window);
    if(wi<0||asof<0)return {rows:[],count:0};
    const rows=[];let count=0;
    for(const [symbol,events] of Object.entries(raw.events)){
      if(!stockEligibility.allowed(symbol)||!events.some(e=>e[0]===asof))continue;
      count++;
      const result=stats(events,asof,window,wi,target);
      if(result.n>=min)rows.push({symbol,sector:raw.sectors[symbol]||'',...result});
    }
    const val=(n)=>n??-Infinity;
    rows.sort((a,b)=>{
      const keys=sort==='wins'?['wins','rate','n']:sort==='median'?['median','rate','n']:['rate','wins','n'];
      for(const k of keys){if(val(a[k])!==val(b[k]))return val(b[k])>val(a[k])?1:-1;}
      return a.symbol.localeCompare(b.symbol);
    });
    return {rows,count};
  }
  function mount(){
    const toggle=document.createElement('button');
    toggle.textContent='20 EMA Smart ▸';toggle.className='primary';
    const hint=document.getElementById('hint');hint.before(toggle);
    const panel=document.createElement('section');
    panel.id='ema20SmartPanel';panel.className='card';panel.hidden=true;
    panel.style.cssText='margin-bottom:14px';
    panel.innerHTML='<div class="mini-hdr"><h3 style="font-size:16px">20 EMA Smart · Historical Run-ups</h3><button id="e20Copy" class="primary" style="margin-left:auto">Copy TV</button><button id="e20Close">Collapse</button></div><div class="mini-hdr" style="margin-top:10px"><strong>Cross date</strong><button id="e20Latest" type="button">Latest</button><button id="e20Yesterday" type="button">1 session ago</button><button id="e20TwoDays" type="button">2 sessions ago</button><button id="e20ThreeDays" type="button">3 sessions ago</button><button id="e20Prev" type="button" aria-label="Previous trading session">◀</button><select id="e20Date" aria-label="Crossover trading date"></select><button id="e20Next" type="button" aria-label="Next trading session">▶</button><button id="e20Replay" type="button">Use replay date</button></div><div class="mini-hdr"><label>Good run-up ≥ <select id="e20Target"><option value="3">3%</option><option value="5" selected>5%</option><option value="7">7%</option><option value="10">10%</option><option value="15">15%</option><option value="20">20%</option></select></label><label>Within <select id="e20Window"><option value="10">10 sessions</option><option value="20" selected>20 sessions</option><option value="40">40 sessions</option></select></label><label>Min. completed <select id="e20Min"><option value="0" selected>All</option><option value="5">5</option><option value="10">10</option><option value="20">20</option><option value="30">30</option></select></label><label>Sort <select id="e20Sort"><option value="rate">Hit rate</option><option value="wins">Good run-up count</option><option value="median">Median run-up</option></select></label></div><div id="e20Info" class="sub" aria-live="polite"></div><div style="overflow:auto;max-height:420px"><table><thead><tr><th>#</th><th>Stock / Sector</th><th>RS</th><th>Past crosses</th><th>Completed</th><th>Good run-ups</th><th>Hit rate</th><th>Median max</th><th>Best max</th><th>Pending / Missing</th><th>History</th><th>Chart</th></tr></thead><tbody id="e20Body"></tbody></table></div><details id="e20Detail" hidden style="margin-top:12px"><summary id="e20DetailTitle"></summary><div style="max-height:300px;overflow:auto"><table><thead><tr><th>Cross date</th><th>Window ended</th><th>Max run-up</th><th>Result</th></tr></thead><tbody id="e20DetailBody"></tbody></table></div></details><div class="sub" style="margin:10px 0 0">Daily close crossed above EMA20. Maximum subsequent high vs signal close; signal-day high excluded. Only complete forward windows known on the selected date count. Each cross is counted, even when windows overlap. No stop-loss or execution costs; hit rate is descriptive, not trade win probability.</div>';
    document.getElementById('actionBar').after(panel);
    const el=id=>document.getElementById(id);
    const pct=v=>v===null?'—':v.toFixed(1)+'%';
    let visible=[], detailSymbol=null, dateSource=null;
    function syncDates(raw){
      const sel=el('e20Date');
      if(dateSource!==raw){
        const previous=sel.value, wasLatest=!dateSource||previous===dateSource.dates.at(-1);
        sel.replaceChildren(...[...raw.dates].reverse().map((d,i)=>new Option(i===0?d+' · Latest':i<=3?d+' · '+i+' session'+(i===1?'':'s')+' ago':d,d)));
        if(!wasLatest&&raw.dates.includes(previous))sel.value=previous;
        dateSource=raw;
      }
      const n=raw.dates.length,i=sel.selectedIndex;
      el('e20Prev').disabled=i<0||i>=n-1;
      el('e20Next').disabled=i<=0;
      ['e20Latest','e20Yesterday','e20TwoDays','e20ThreeDays'].forEach((id,j)=>{el(id).disabled=j>=n;el(id).setAttribute('aria-pressed',String(i===j));});
      el('e20Replay').disabled=!raw.dates.includes(document.getElementById('dateSelect').value);
    }
    function selectOffset(i){const sel=el('e20Date');if(i>=0&&i<sel.options.length){sel.selectedIndex=i;render();}}

    const cell=(tr,v,cls)=>{const td=tr.insertCell();td.textContent=v;if(cls)td.className=cls;return td};
    function showDetail(symbol){
      const row=visible.find(r=>r.symbol===symbol),raw=window.RS_DATA?.ema20_history;
      const detail=el('e20Detail');
      if(!row||!raw){detail.hidden=true;detail.open=false;detailSymbol=null;return;}
      detailSymbol=symbol;detail.hidden=false;detail.open=true;
      const horizon=Number(el('e20Window').value),target=Number(el('e20Target').value),wi=raw.windows.indexOf(horizon);
      el('e20DetailTitle').textContent=symbol+' · '+row.wins+' / '+row.n+' completed crosses reached '+target+'%';
      const body=el('e20DetailBody');body.replaceChildren();
      [...row.done].reverse().forEach(e=>{
        const tr=body.insertRow(),win=e[wi+1]>=target;
        cell(tr,raw.dates[e[0]]);cell(tr,raw.dates[e[0]+horizon]);cell(tr,pct(e[wi+1]));cell(tr,win?'Reached target':'Below target',win?'up':'dn');
      });
    }
    function render(){
      const raw=window.RS_DATA?.ema20_history;
      const body=el('e20Body');body.replaceChildren();visible=[];
      if(!raw||raw.version!==1){el('e20Info').textContent='Regenerate the dashboard data using build_rs_rank.py --cache to activate this scanner.';el('e20Copy').textContent='Copy TV (0)';showDetail(null);return;}
      syncDates(raw);
      const selected=el('e20Date').value,asof=raw.dates.indexOf(selected);
      const target=Number(el('e20Target').value),horizon=Number(el('e20Window').value),min=Number(el('e20Min').value);
      const result=scan(raw,asof,horizon,target,min,el('e20Sort').value);
      // Do not mix the main dashboard's date with the scanner's independent date.
      const snap=window.RS_DATA.snapshots?.[selected];
      const rs=new Map((snap||[]).flatMap(sec=>(sec[6]||[]).map(st=>[st[0],{t0:st[1],price:st[9]}])));
      visible=result.rows;
      el('e20Info').textContent=selected+' · '+result.count+' bullish daily EMA20 crosses · '+visible.length+' shown · '+(result.count-visible.length)+' excluded by history filter · Latest cached session '+raw.dates.at(-1)+(!snap?' · RS/price snapshot unavailable for this date':'');
      el('e20Copy').textContent='Copy TV ('+visible.length+')';
      visible.forEach((r,i)=>{
        const tr=body.insertRow();cell(tr,i+1);
        const stock=cell(tr,r.symbol);const sec=document.createElement('div');sec.className='sub';sec.style.margin='2px 0';sec.textContent=r.sector;stock.append(sec);
        const match=rs.get(r.symbol);if(Number.isFinite(match?.price)){const price=document.createElement('div');price.className='snapshot-price';price.textContent='₹'+match.price.toFixed(2);stock.append(price);}cell(tr,match?match.t0.toFixed(1):'—');
        cell(tr,r.total);cell(tr,r.n);cell(tr,r.wins,'up');cell(tr,pct(r.rate),r.rate===null?'':r.rate>=70?'up':r.rate<40?'dn':'');
        cell(tr,pct(r.median));cell(tr,pct(r.best));cell(tr,r.pending+' / '+r.missing);
        const history=document.createElement('button');history.type='button';history.textContent='View';history.onclick=()=>showDetail(r.symbol);cell(tr,'').append(history);
        const tv=document.createElement('a');tv.className='tv-btn';tv.textContent='TV ↗';tv.target='_blank';tv.rel='noopener noreferrer';tv.href='https://www.tradingview.com/chart/?symbol='+encodeURIComponent('NSE:'+r.symbol);cell(tr,'').append(tv);
      });
      if(!visible.length){const td=body.insertRow().insertCell();td.colSpan=12;td.textContent=result.count?'All '+result.count+' crosses are excluded by the minimum completed-history filter. Select All to reveal them.':'No bullish EMA20 crosses on '+selected+'. Try an earlier trading session.';}
      showDetail(detailSymbol);
    }
    function setOpen(open){panel.hidden=!open;toggle.textContent=open?'20 EMA Smart ▾':'20 EMA Smart ▸';toggle.setAttribute('aria-expanded',String(open));if(open)render();}
    toggle.setAttribute('aria-controls',panel.id);toggle.setAttribute('aria-expanded','false');toggle.onclick=()=>setOpen(panel.hidden);
    el('e20Close').onclick=()=>setOpen(false);
    ['e20Latest','e20Yesterday','e20TwoDays','e20ThreeDays'].forEach((id,i)=>el(id).onclick=()=>selectOffset(i));
    el('e20Prev').onclick=()=>selectOffset(el('e20Date').selectedIndex+1);
    el('e20Next').onclick=()=>selectOffset(el('e20Date').selectedIndex-1);
    el('e20Date').onchange=render;
    el('e20Replay').onclick=()=>{const d=document.getElementById('dateSelect').value;if(dateSource?.dates.includes(d)){el('e20Date').value=d;render();}};
    ['e20Target','e20Window','e20Min','e20Sort'].forEach(id=>el(id).onchange=render);
    el('e20Copy').onclick=async()=>{const txt=visible.map(r=>'NSE:'+r.symbol).join(',');if(!txt)return;try{await navigator.clipboard.writeText(txt);el('e20Copy').textContent='Copied '+visible.length;}catch(e){window.prompt('Copy TradingView symbols',txt);}};
    const prevRender=renderDate;renderDate=function(...args){const out=prevRender.apply(this,args);if(!panel.hidden)render();return out;};
  }
  document.addEventListener('DOMContentLoaded',mount);
  return {stats,scan};
})();
