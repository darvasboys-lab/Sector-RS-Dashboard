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
      decorateWatch();decorateAll();
      return true;
    }
    const header=body.closest('table').tHead.rows[0];
    for(const label of ['Added CMP / date','Latest CMP','Since added %','1D %','Track']){
      const th=document.createElement('th');th.textContent=label;header.append(th);
    }
    const pct=v=>v===null?'—':(v>=0?'+':'')+v.toFixed(2)+'%';
    const money=v=>Number.isFinite(v)?'₹'+v.toFixed(2):'—';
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
    save.addEventListener('click',()=>{const list=new Set(symbols());let changed=false;for(const symbol of Object.keys(records)){if(!list.has(symbol)){delete records[symbol];changed=true;}}if(changed)persist();decorateWatch();decorateAll();});
    decorateWatch();decorateAll();
  }
  document.addEventListener('DOMContentLoaded',mount);
  return {change,priceIndex};
})();
