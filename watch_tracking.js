/* Persistent watchlist entry-price tracking; latest cached daily prices, not streaming quotes. */
const watchTracking=(()=>{
  const KEY='SectorRS.watchTracking.v1';
  function change(price,base){return Number.isFinite(price)&&price>0&&Number.isFinite(base)&&base>0?(price/base-1)*100:null;}
  function priceIndex(data){
    const dates=[...new Set((data?.daily_dates||[]).map(d=>d[0]))].sort();
    const latest=dates.at(-1),previous=dates.at(-2);
    const collect=d=>new Map((data?.snapshots?.[d]||[]).flatMap(sec=>(sec[6]||[]).filter(st=>Number.isFinite(st[9])&&st[9]>0).map(st=>[st[0],st[9]])));
    return {latest,previous,now:collect(latest),prior:collect(previous)};
  }
  function dockRows(symbols,prices,data,allowed){
    const rs=new Map((data?.snapshots?.[prices.latest]||[]).flatMap(sec=>(sec[6]||[]).map(st=>[st[0],st[1]])));
    return [...new Set(symbols)].filter(allowed).map(symbol=>({
      symbol,price:prices.now.get(symbol)??null,change:change(prices.now.get(symbol),prices.prior.get(symbol)),rs:rs.get(symbol)??null
    })).sort((a,b)=>(b.rs??-1)-(a.rs??-1)||a.symbol.localeCompare(b.symbol));
  }
  function mount(){
    const el=id=>document.getElementById(id),input=el('mwInput'),save=el('mwSave'),body=el('mwBody');
    if(!input||!save||!body)return;
    const prices=priceIndex(window.RS_DATA);
    let records={};try{const old=JSON.parse(localStorage.getItem(KEY)||'{}');if(old&&typeof old==='object'&&!Array.isArray(old))records=old;}catch(_){}
    const symbols=()=>[...new Set(input.value.toUpperCase().split(/[\s,;]+/).map(s=>s.replace(/^NSE:/,'').replace(/\.NS$/,'')).filter(s=>/^[A-Z0-9&_-]+$/.test(s)))];
    const has=s=>Object.hasOwn(records,s)&&Number.isFinite(records[s]?.price)&&records[s].price>0;
    const note=document.createElement('div');note.className='sub';note.style.margin='6px 0';note.setAttribute('aria-live','polite');
    note.textContent='Tracking uses latest cached Yahoo daily prices ('+(prices.latest||'unavailable')+'). Since added = change from saved entry price; 1D % = change from previous cached session. RS Chg remains separate.';
    el('mwInfo').after(note);
    const message=document.createElement('div');message.className='sub';message.setAttribute('role','status');note.after(message);
    function persist(){try{localStorage.setItem(KEY,JSON.stringify(records));return true;}catch(_){return false;}}
    function add(symbol,source){
      if(!stockEligibility.allowed(symbol)){message.textContent=symbol+' excluded by global eligibility.';return false;}
      const p=prices.now.get(symbol);
      if(!Number.isFinite(p)||p<=0){message.textContent=symbol+': latest cached price unavailable. Refresh Yahoo data first.';return false;}
      if(!has(symbol))records[symbol]={price:p,date:prices.latest,addedAt:new Date().toISOString(),source};
      const ok=persist(),list=symbols();
      if(!list.includes(symbol))list.push(symbol);
      input.value=list.join(', ');save.click();
      message.textContent=symbol+' · saved reference ₹'+records[symbol].price.toFixed(2)+' ('+records[symbol].date+')'+(ok?'':' · Browser storage unavailable; tracking is temporary.');
      decorateWatch();decorateAll();drawDock();
      return true;
    }
    const header=body.closest('table').tHead.rows[0];
    for(const label of ['Added CMP / date','Latest CMP','Since added %','1D %','Track']){
      const th=document.createElement('th');th.textContent=label;header.append(th);
    }
    const pct=v=>v===null?'—':(v>=0?'+':'')+v.toFixed(2)+'%';
    const money=v=>Number.isFinite(v)?'₹'+v.toFixed(2):'—';
    const dock=document.createElement('aside');dock.id='fixedWatchlist';dock.setAttribute('aria-label','Fixed watchlist');
    const style=document.createElement('style');
    style.textContent=
      '#fixedWatchlist{position:fixed;top:12px;right:10px;width:252px;box-sizing:border-box;z-index:300;background:#161b22;border:1px solid #30363d;border-radius:10px;box-shadow:0 6px 22px #0005;overflow:hidden;font-variant-numeric:tabular-nums;display:flex;flex-direction:column;max-height:calc(100dvh - 24px)}'+
      '#fixedWatchlist .fw-head{display:flex;align-items:center;gap:5px;padding:9px 9px 5px}#fixedWatchlist .fw-title{font-size:12px;font-weight:800;flex:1;letter-spacing:.25px}#fixedWatchlist .fw-head button{padding:3px 6px;font-size:11px;min-width:25px}'+
      '#fixedWatchlist .fw-date{font-size:10px;color:#8b949e;padding:0 9px 7px}#fixedWatchlist .fw-columns,#fixedWatchlist .fw-row{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,.95fr) minmax(0,.76fr) 23px;align-items:center;gap:5px;padding:6px 8px}#fixedWatchlist .fw-columns{font-size:10px;color:#8b949e;border-top:1px solid #30363d;border-bottom:1px solid #30363d;background:#11151b}'+
      '#fixedWatchlist .fw-columns span:not(:first-child),#fixedWatchlist .fw-row span:not(:first-child){text-align:right;white-space:nowrap}#fixedWatchlist .fw-rows{overflow-y:auto;min-height:0;max-height:calc(100dvh - 102px);overscroll-behavior:contain}'+
      '#fixedWatchlist .fw-row{width:100%;box-sizing:border-box;border:0;border-bottom:1px solid #21262d;border-radius:0;background:transparent;text-align:left;font:500 11px system-ui;color:#e6edf3;min-height:30px;cursor:pointer}#fixedWatchlist .fw-row:hover{background:#263344}#fixedWatchlist .fw-trash{display:grid;place-items:center;color:#f85149;background:transparent;border:0;padding:3px;min-width:0;width:23px;height:24px;border-radius:4px;cursor:pointer}#fixedWatchlist .fw-trash:hover{background:#f8514922;color:#ff7b72}#fixedWatchlist .fw-trash svg{width:13px;height:13px;pointer-events:none}#fixedWatchlist .fw-clear{font-size:10px;color:#f85149;background:transparent;border:1px solid #f8514966;border-radius:4px;padding:3px 6px;cursor:pointer}#fixedWatchlist .fw-clear:hover{background:#f8514922}#fixedWatchlist .fw-clear:disabled{opacity:.35;cursor:default}#fixedWatchlist .fw-date{display:flex;align-items:center;justify-content:space-between;gap:4px}#fixedWatchlist .fw-row:focus-visible{outline:1px solid #58a6ff}#fixedWatchlist .fw-row span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:700}#fixedWatchlist .fw-empty{padding:12px 8px;font-size:11px;color:#8b949e}#fixedWatchlist .fw-body[hidden]{display:none}'+
      '@media(min-width:1150px){#fixedWatchlist.fw-min{width:170px}}'+
      '@media(max-width:1149px){#fixedWatchlist{width:230px;max-width:52vw;top:8px;right:8px;max-height:42dvh}#fixedWatchlist .fw-rows{max-height:30dvh}#fixedWatchlist .fw-row{font-size:10px;gap:3px;padding:5px}#fixedWatchlist.fw-min{width:150px}}';
    document.head.append(style);
    dock.innerHTML='<div class="fw-head"><span class="fw-title">MY WATCHLIST <span id="fwCount"></span></span><button type="button" id="fwManage" title="Open full watchlist">↗</button><button type="button" id="fwToggle" aria-label="Minimize fixed watchlist" aria-expanded="true">−</button></div><div class="fw-body" id="fwBody"><div class="fw-date"><span id="fwDate"></span><button type="button" id="fwClear" class="fw-clear" title="Remove every saved watchlist stock">Clear all</button></div><div class="fw-columns"><span>Stock</span><span>CMP ₹</span><span>1D %</span><span></span></div><div class="fw-rows" id="fwRows"></div></div>';
    document.body.append(dock);
    const dockKey='SectorRS.fixedWatchlistMin.v1';
    function minimize(v){
      dock.classList.toggle('fw-min',v);
      el('fwBody').hidden=v;el('fwToggle').textContent=v?'+':'−';
      el('fwToggle').setAttribute('aria-expanded',String(!v));el('fwToggle').setAttribute('aria-label',v?'Expand fixed watchlist':'Minimize fixed watchlist');
      try{localStorage.setItem(dockKey,v?'1':'0');}catch(_){}
    }
    let initialMin=false;try{initialMin=localStorage.getItem(dockKey)==='1';}catch(_){}
    minimize(initialMin);
    el('fwToggle').onclick=()=>minimize(!dock.classList.contains('fw-min'));
    el('fwManage').onclick=()=>{
      const panel=el('sectorRsWatchlist');if(!panel)return;
      if(panel.hidden)document.querySelector('[aria-controls="sectorRsWatchlist"]')?.click();
      panel.scrollIntoView({behavior:'smooth',block:'start'});
    };
    function removeStock(symbol){
      delete records[symbol];persist();
      input.value=symbols().filter(x=>x!==symbol).join(', ');
      save.click();message.textContent=symbol+' removed from watchlist.';
    }
    el('fwClear').onclick=()=>{
      const count=symbols().length;if(!count)return;
      if(!window.confirm('Clear all '+count+' saved watchlist stocks and their tracking baselines?'))return;
      records={};persist();input.value='';save.click();
      message.textContent='Watchlist cleared.';
    };
    function drawDock(){
      const rows=dockRows(symbols(),prices,window.RS_DATA,s=>stockEligibility.allowed(s));
      const host=el('fwRows'),scroll=host.scrollTop;
      el('fwCount').textContent='('+rows.length+')';
      el('fwClear').disabled=symbols().length===0;
      const hasLive=rows.some(r=>window.sectorFyers?.quote(r.symbol));
      el('fwDate').textContent=hasLive?'FYERS quotes · cached fallback':'Cached daily close · '+(prices.latest||'unavailable');
      host.replaceChildren();
      if(!rows.length){const empty=document.createElement('div');empty.className='fw-empty';empty.textContent='Add eligible stocks to your watchlist.';host.append(empty);return;}
      for(const r of rows){
        const row=document.createElement('div');row.className='fw-row';row.tabIndex=0;row.setAttribute('role','group');row.setAttribute('aria-label',r.symbol+' quote and removal controls');
        const live=window.sectorFyers?.quote(r.symbol),p=live?live.price:r.price,ch=live?live.changePct:r.change;
        row.title=r.symbol+' · '+(live?'FYERS quote received '+live.receivedAt:'Latest cached quote')+'; click to open watchlist charts';
        for(const [value,color] of [[r.symbol,null],[Number.isFinite(p)?p.toFixed(2):'—',live?'#92caff':null],[pct(ch),ch===null?'#8b949e':ch>0?'#4ade80':ch<0?'#f85149':'#8b949e']]){
          const span=document.createElement('span');span.textContent=value;if(color)span.style.color=color;row.append(span);
        }
        row.onclick=()=>document.dispatchEvent(new CustomEvent('sectorrs:open-watchlist-chart',{detail:{list:rows.map(x=>({symbol:x.symbol,rs:Number.isFinite(x.rs)?x.rs.toFixed(1):''})),symbol:r.symbol,date:prices.latest,trigger:row}}));
        row.onkeydown=e=>{if(e.target===row&&(e.key==='Enter'||e.key===' ')){e.preventDefault();row.click();}};
        const trash=document.createElement('button');trash.type='button';trash.className='fw-trash';
        trash.title='Remove '+r.symbol;trash.setAttribute('aria-label',trash.title);
        trash.innerHTML='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 10v6M14 10v6"/></svg>';
        trash.onclick=e=>{e.stopPropagation();removeStock(r.symbol);};
        row.append(trash);host.append(row);
      }
      host.scrollTop=scroll;
    }
    function cell(row,txt){const td=row.insertCell();td.dataset.watchMetric='1';td.textContent=txt;return td;}
    function percent(row,v){const td=cell(row,pct(v));if(v!==null)td.className=v>=0?'up':'dn';}
    function rowSymbol(row,idx){const td=row.cells[idx];return (td?.querySelector('strong')?.textContent||td?.firstChild?.textContent||'').trim();}
    function decorateWatch(){
      for(const row of body.rows){
        if(row.cells.length<11)continue;
        const s=rowSymbol(row,1);if(!s)continue;
        row.querySelectorAll('[data-watch-metric]').forEach(td=>td.remove());
        const record=has(s)?records[s]:null,p=prices.now.get(s);
        const entry=cell(row,record?money(record.price):'—');
        if(record){const d=document.createElement('div');d.className='sub';d.style.margin='2px 0';d.textContent=record.date;entry.append(d);entry.title='Added from '+(record.source||'Watchlist');}
        const current=cell(row,money(p));current.title=prices.latest||'No cached quote';
        percent(row,change(p,record?.price));percent(row,change(p,prices.prior.get(s)));
        const td=cell(row,''),button=document.createElement('button');button.type='button';button.style.cssText='font-size:11px;padding:4px 6px';
        button.textContent=record?'Remove':'Track';button.title=record?'Remove stock and saved tracking baseline':'Save latest cached CMP as baseline';
        button.onclick=e=>{e.stopPropagation();if(record){delete records[s];persist();input.value=symbols().filter(x=>x!==s).join(', ');save.click();message.textContent=s+' removed from watchlist.';decorateAll();}else add(s,'My Watchlist');};
        td.append(button);
      }
    }
    const sources={scBody:['Sector Catch-Up Radar',1],msBody:['Sector divergence',1],msPlanBody:['Master entry plans',1],stockBody:['Sector stocks',1],e20Body:['20 EMA Smart',1],cleanRsiBody:['Clean RSI Cross',1],rlBody:['Resilient Leaders',1],trBody:['10 EMA Trend Riders',1],prDivBody:['Flat Price + Rising RSI',0]};
    function decorate(id){
      const tableBody=el(id);if(!tableBody)return;
      const [source,idx]=sources[id],list=new Set(symbols());
      for(const row of tableBody.rows){
        if(row.cells.length<5)continue;
        const s=rowSymbol(row,idx);if(!s||!stockEligibility.allowed(s))continue;
        let button=row.querySelector('[data-add-watch]');
        if(!button){button=document.createElement('button');button.type='button';button.dataset.addWatch=s;button.style.cssText='display:block;margin-top:4px;padding:4px 7px;font-size:11px;white-space:nowrap';row.cells[idx].append(button);}
        const tracked=list.has(s)&&has(s);
        button.textContent=tracked?'✓ Watchlist':'+ Watchlist';button.disabled=tracked||!prices.now.has(s);
        button.title=tracked?'Already tracking from ₹'+records[s].price.toFixed(2):prices.now.has(s)?'Add at latest cached CMP '+money(prices.now.get(s)):'Latest cached CMP unavailable';
        button.onclick=e=>{e.preventDefault();e.stopPropagation();if(add(s,source)){button.textContent='✓ Watchlist';button.disabled=true;}};
      }
    }
    function decorateAll(){Object.keys(sources).forEach(decorate);}
    // Watch existing row renders only, not cell mutations made by this module.
    for(const id of Object.keys(sources)){const b=el(id);if(b)new MutationObserver(()=>decorate(id)).observe(b,{childList:true});}
    new MutationObserver(()=>decorateWatch()).observe(body,{childList:true});
    save.addEventListener('click',()=>{const list=new Set(symbols());let changed=false;for(const symbol of Object.keys(records)){if(!list.has(symbol)){delete records[symbol];changed=true;}}if(changed)persist();decorateWatch();decorateAll();drawDock();});
    decorateWatch();decorateAll();drawDock();
    document.addEventListener('sectorrs:fyers-quotes',drawDock);
  }
  document.addEventListener('DOMContentLoaded',mount);
  return {change,priceIndex,dockRows};
})();
