/* Daily RSI(50) and EMA(23) of RSI, anchored to the selected replay date. */
const rsiMiniChart = (() => {
  let source, dates, decoded = new Map();
  function chart(symbol, date, large = false, size = {}, fixed = false) {
    const raw = window.RS_DATA?.rsi_charts;
    const empty = '<div class="rsi-mini-note">RSI50 chart unavailable</div>';
    if (!raw || raw.version !== 1) return '<div class="rsi-mini-note">Rebuild data for RSI50 chart</div>';
    if (raw !== source) {
      source = raw;
      dates = new Map(raw.dates.map((d, i) => [d, i]));
      decoded = new Map();
    }
    const end = dates.get(date);
    if (end === undefined || !Object.hasOwn(raw.series, symbol)) return empty;
    if (!decoded.has(symbol)) {
      try {
        const bytes = Uint8Array.from(atob(raw.series[symbol]), c => c.charCodeAt(0));
        if (bytes.length !== raw.dates.length * 4) return empty;
        decoded.set(symbol, new DataView(bytes.buffer));
      } catch (_) { return empty; }
    }
    const view = decoded.get(symbol);
    const historyStart = Math.max(0, end - raw.bars + 1);
    const read = (i, line) => {
      const v = view.getUint16(i * 4 + line * 2, true);
      return v <= 1000 ? v / 10 : null;
    };
    // Home thumbnails focus on the latest crossover known on the replay date.
    let cross = -1, direction = '', fraction = 1;
    if (!large) {
      for (let i = end; i > historyStart; i--) {
        const a=read(i-1,0), b=read(i-1,1), c=read(i,0), d=read(i,1);
        if ([a,b,c,d].some(v=>v===null)) continue;
        const before=a-b, after=c-d;
        if ((before<=0 && after>0) || (before>=0 && after<0)) {
          cross=i;direction=after>0?'Bullish':'Bearish';
          fraction=-before/(after-before);
          break;
        }
      }
    }
    const start=large?historyStart:Math.max(historyStart,cross>=0?Math.min(cross-10,end-17):end-17);
    const last = [read(end, 0), read(end, 1)];
    if (last.some(v => v === null)) return empty;
    const W = large ? Math.max(240, Math.round(size.width || 960)) : 160;
    const H = large ? Math.max(120, Math.round(size.height || 620)) : 96;
    const left = large ? 52 : 23, right = large ? 22 : 5;
    const top = large ? 18 : 8, bottom = large ? 38 : 8;
    let lo = 0, hi = 100, step = 10;
    if (!large || !fixed) {
      let min = Infinity, max = -Infinity;
      for (let i = start; i <= end; i++) {
        for (let line = 0; line < 2; line++) {
          const v = read(i, line);
          if (v !== null) { min = Math.min(min,v); max = Math.max(max,v); }
        }
      }
      const center = (min + max) / 2;
      const span = Math.max(large?10:4, (max-min)*(large?1.20:1.18));
      const lower = Math.max(0, center-span/2), upper = Math.min(100, center+span/2);
      const target = large?Math.max(3, Math.min(9, Math.floor((H-top-bottom)/54))):4;
      step = [1,2,2.5,5,10,20,25,50].find(v=>v >= (upper-lower)/target) || 50;
      lo = Math.max(0, Math.floor(lower/step)*step);
      hi = Math.min(100, Math.ceil(upper/step)*step);
    }
    const x = i => left + (W-left-right) * (i-start) / Math.max(1,end-start);
    const y = v => top + (H-top-bottom) * (hi-v)/(hi-lo);
    function path(line) {
      let d = '', active = false;
      for (let i = start; i <= end; i++) {
        const v = read(i, line);
        if (v === null) { active = false; continue; }
        d += (active ? 'L' : 'M') + x(i).toFixed(2) + ',' + y(v).toFixed(2);
        active = true;
      }
      return d;
    }
    const refs = [30,50,70].filter(v=>v>=lo && v<=hi);
    const guides = refs.map(v => `<line x1="${left}" x2="${W-right}" y1="${y(v)}" y2="${y(v)}" stroke="${large&&v===50?"#8291a3":"#485361"}" stroke-dasharray="${large?"6 6":"3 3"}"/>`).join("");
    let axes = large?"":[lo,hi].map(v=>`<text x="${left-3}" y="${y(v)+3}" text-anchor="end" fill="#8b949e" font-size="9">${Number(v.toFixed(1))}</text>`).join("");
    if (large) {
      const ticks = []; for(let v=lo;v<=hi+1e-6;v+=step) ticks.push(v);
      if(ticks[ticks.length-1] < hi) ticks.push(hi);
      const xt = Math.max(2, Math.min(8, Math.floor((W-left-right)/115)));
      const positions = [...new Set(Array.from({length:xt},(_,j)=>Math.round(start+(end-start)*j/(xt-1))))];
      axes = ticks.map(v=>`<line x1="${left}" x2="${W-right}" y1="${y(v)}" y2="${y(v)}" stroke="#252d39"/><text x="${left-9}" y="${y(v)+5}" text-anchor="end" fill="#c9d1d9" font-size="14">${Number(v.toFixed(1))}</text>`).join("") + positions.map(i=>`<line x1="${x(i)}" x2="${x(i)}" y1="${top}" y2="${H-bottom}" stroke="#252d39"/><text x="${x(i)}" y="${H-12}" text-anchor="${i===start?"start":i===end?"end":"middle"}" fill="#c9d1d9" font-size="13">${W<500?raw.dates[i].slice(5):raw.dates[i]}</text>`).join("") + `<path d="M${left},${top}V${H-bottom}H${W-right}" stroke="#687585" fill="none"/>`;
    }
    const crossing = !large && cross>start ? (() => {
      const px=x(cross-1)+(x(cross)-x(cross-1))*fraction;
      const py=y(read(cross-1,0)+(read(cross,0)-read(cross-1,0))*fraction);
      const color=direction==='Bullish'?'#3fb950':'#f85149';
      return `<line x1="${px}" x2="${px}" y1="${top}" y2="${H-bottom}" stroke="${color}" stroke-opacity=".5" stroke-dasharray="3 3"/><circle cx="${px}" cy="${py}" r="3" fill="${color}" stroke="#0d1117" stroke-width="1"/>`;
    })() : "";
    const svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Daily RSI 50 and EMA 23, last ${end-start+1} bars through ${date}; Y axis ${lo} to ${hi}">${axes}${guides}<path d="${path(0)}" fill="none" stroke="#a78bfa" stroke-linejoin="round" stroke-width="${large?2.8:1.7}"/><path d="${path(1)}" fill="none" stroke="#f5b942" stroke-linejoin="round" stroke-width="${large?2.5:1.5}"/>${crossing}<circle cx="${x(end)}" cy="${y(last[0])}" r="${large?4:2}" fill="#a78bfa"/><circle cx="${x(end)}" cy="${y(last[1])}" r="${large?4:2}" fill="#f5b942"/></svg>`;
    const values = `<div class="rsi-mini-values"><span>RSI50 ${last[0].toFixed(1)}</span><span>EMA23 ${last[1].toFixed(1)}</span></div>`;
    const crossLabel = cross>=0 ? `<div class="rsi-cross-label" style="color:${direction==='Bullish'?'#3fb950':'#f85149'}">${direction} cross · ${raw.dates[cross]}</div>` : '<div class="rsi-cross-label">No recent cross · last 18 bars</div>';
    return large ? `<div class="rsi-large-chart">${svg}${values}</div>` : `<button type="button" class="rsi-mini rsi-open" title="Open large RSI chart" aria-label="Open large RSI chart">${svg}${values}${crossLabel}</button>`;
  }
  return chart;
})();

/* RSI gallery: rank order is taken from the actual visible table. */
(() => {
  const css = document.createElement('style');
  css.textContent = `
    button.rsi-open { display:block; text-align:left; padding:0; border:0; background:transparent; cursor:zoom-in; }
    .rsi-cross-label { font-size:10px; line-height:1.3; color:#8b949e; margin-top:2px; white-space:normal; }
    button.rsi-open:hover svg, button.rsi-open:focus-visible svg { border-color:#a78bfa; }
    #rsiGallery { box-sizing:border-box; width:98vw; max-width:98vw; height:96vh; max-height:96vh; height:96dvh; max-height:96dvh; overflow:hidden; border:1px solid #30363d; border-radius:14px; padding:clamp(12px,2vw,24px); background:#161b22; color:#e6edf3; }
    #rsiGallery[open] { display:flex; flex-direction:column; gap:6px; }
    #rsiGallery header, #rsiGallery footer { flex:0 0 auto; }
    #rsiGalleryPlot { flex:1 1 0; min-height:0; min-width:0; display:flex; flex-direction:column; overflow:hidden; }
    #rsiGalleryPlot .rsi-large-chart { flex:1; min-height:0; display:flex; flex-direction:column; }
    #rsiGalleryPlot { cursor:pointer; }
    #rsiGalleryWorkspace { flex:1 1 0; min-height:0; min-width:0; display:flex; gap:10px; overflow:hidden; }
    #rsiGalleryList { flex:0 0 clamp(138px,17vw,220px); min-width:0; display:flex; flex-direction:column; border:1px solid #30363d; border-radius:8px; background:#11151b; overflow:hidden; }
    #rsiGalleryList[hidden] { display:none; }
    #rsiGalleryListHead { padding:8px; font-size:12px; font-weight:700; color:#c9d1d9; border-bottom:1px solid #30363d; }
    #rsiGalleryListRows { overflow-y:auto; flex:1; min-height:0; }
    #rsiGalleryListRows button { display:flex; align-items:center; gap:5px; width:100%; min-height:29px; border:0; border-bottom:1px solid #21262d; border-radius:0; background:transparent; color:#c9d1d9; text-align:left; padding:5px 8px; font-size:11px; font-weight:500; }
    #rsiGalleryListRows button[aria-current="true"] { background:#173b25; color:#7ee787; font-weight:800; border-left:3px solid #3fb950; }
    #rsiGalleryListRows .gallery-symbol { flex:1; overflow:hidden; text-overflow:ellipsis; }
    #rsiGalleryListRows .gallery-rank { color:#8b949e; font-variant-numeric:tabular-nums; }
    tr.gallery-stock-row { cursor:pointer; } tr.gallery-stock-row:hover { outline:1px solid #48566a; outline-offset:-1px; }
    tr.gallery-stock-row:focus-visible { outline:2px solid #65d928; outline-offset:-2px; }
    @media(max-width:600px){#rsiGalleryList{flex-basis:112px}#rsiGalleryListRows button{font-size:10px;padding:4px}#rsiGalleryListRows .gallery-rs{display:none}}

    #rsiGalleryPlot:focus-visible { outline:2px solid #a78bfa; outline-offset:2px; }
    #rsiGallery .price-chart-values { display:flex; flex-wrap:wrap; gap:5px 18px; font-size:13px; font-variant-numeric:tabular-nums; padding:4px 0; flex:0 0 auto; }
    #rsiGallery button[hidden] { display:none; }
    #rsiGallery::backdrop { background:rgba(0,0,0,.76); }
    #rsiGallery header, #rsiGallery footer { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:10px; }
    #rsiGallery h2 { font-size:clamp(20px,3vw,30px); margin:0; }
    #rsiGallery button { min-height:44px; padding:8px 15px; font-weight:600; }
    #rsiGallery button:disabled { opacity:.35; cursor:default; }
    #rsiGallery .rsi-large-chart svg { display:block; width:100%; flex:1 1 0; min-height:0; height:0; background:#0d1117; border:1px solid #30363d; border-radius:8px; box-sizing:border-box; }
    #rsiGallery .rsi-mini-values { font-size:15px; gap:20px; padding:0; height:26px; align-items:center; flex:0 0 26px; }
    #rsiGallery .rsi-mini-note { font-size:15px; padding:48px 0; text-align:center; }
    #rsiGallery .rsi-gallery-meta { color:#8b949e; font-size:13px; margin:3px 0; }
    #rsiGallery progress { width:100%; height:5px; flex:0 0 5px; accent-color:#a78bfa; margin:2px 0; }
    #rsiGallery select { max-width:100%; }
    #rsiGallery .rsi-gallery-tools { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
    #rsiGalleryTv { display:inline-flex; align-items:center; min-height:44px; box-sizing:border-box; padding:8px 15px; }
    #rsiGalleryTransfer { color:#8b949e; font-size:12px; min-height:14px; }
    #rsiGalleryTransfer:empty { display:none; }
    #rsiGalleryScale[aria-pressed="true"] { background:#30363d; }
    @media(max-height:440px) { #rsiGallery { padding:8px; overflow:auto; } #rsiGalleryPlot { min-height:150px; } #rsiGallery .rsi-gallery-help { display:none; } #rsiGallery button { min-height:32px; } }
  `;
  document.head.append(css);
  const stockLists={
    mwBody:{label:'My Watchlist',col:1,rs:3},
    stockBody:{label:'Sector stocks',col:1,rs:2},
    e20Body:{label:'20 EMA Smart',col:1,rs:2,date:'e20Date'},
    cleanRsiBody:{label:'Clean RSI Crossovers',col:1,rs:2},
    rlBody:{label:'Resilient Leaders',col:1,rs:2},
    trBody:{label:'10 EMA Trend Riders',col:1,rs:2},
    scBody:{label:'Sector Catch-Up Radar',col:1,rs:4},
    msBody:{label:'Sector Divergence',col:1,rs:2},
    msPlanBody:{label:'Master Entry Plans',col:1,rs:2},
    prDivBody:{label:'Flat Price + Rising RSI',col:0,rs:null}
  };
  function rowItem(row,id){
    const cfg=stockLists[id];
    if(!cfg||!row||row.hidden||row.cells.length<5)return null;
    const cell=row.cells[cfg.col];
    const symbol=(cell?.querySelector('strong')?.textContent||cell?.firstChild?.textContent||'').trim();
    if(!/^[A-Z0-9&_.-]+$/.test(symbol)||!stockEligibility.allowed(symbol))return null;
    return {symbol,rs:cfg.rs===null?'':row.cells[cfg.rs]?.textContent.trim()||''};
  }
  function unique(list){const seen=new Set();return list.filter(r=>r&&!seen.has(r.symbol)&&seen.add(r.symbol));}
  function rows(id){
    const body=document.getElementById(id);
    return body?unique(Array.from(body.rows).map(r=>rowItem(r,id))):[];
  }
  function watchlist(){return rows('mwBody');}
  function tvList(list) {
    return [...new Set(list.map(r=>String(r.symbol).toUpperCase()).filter(s=>/^[A-Z0-9&_.-]+$/.test(s)))].map(s=>'NSE:'+s).join(',');
  }
  function tvUrl(symbol) {
    return 'https://www.tradingview.com/chart/?symbol='+encodeURIComponent('NSE:'+symbol);
  }
  async function copyList(txt) {
    if(!txt)return false;
    // Synchronous fallback works from local file pages and before opening a new tab.
    const previous=document.activeElement;
    const box=document.createElement('textarea');
    box.value=txt;box.readOnly=true;
    box.style.cssText='position:fixed;left:-9999px;top:0;opacity:0';
    (dialog?.open?dialog:document.body).append(box);
    let ok=false;
    try {box.select();ok=document.execCommand('copy');}catch(_){}
    finally {box.remove();previous?.focus?.({preventScroll:true});}
    if(ok)return true;
    try {await navigator.clipboard.writeText(txt);return true;}catch(_){return false;}
  }
  function exportList(list) {
    const txt=tvList(list);
    if(!txt)return;
    const url=URL.createObjectURL(new Blob([txt],{type:'text/plain;charset=utf-8'}));
    const link=document.createElement('a');
    link.href=url;link.download='SectorRS-watchlist.txt';
    document.body.append(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  let dialog, items=[], index=0, date='', label='', opener, fixedScale=false, lastSize='', chartMode='rsi', plotRequest=0;
  function init() {
    if(dialog) return;
    dialog=document.createElement('dialog');
    dialog.id='rsiGallery';
    dialog.setAttribute('aria-labelledby','rsiGalleryTitle');
    dialog.innerHTML='<header><div><h2 id="rsiGalleryTitle"></h2><div class="rsi-gallery-meta" id="rsiGalleryMeta"></div></div><div class="rsi-gallery-tools"><a class="tv-btn" id="rsiGalleryTv" target="_blank" rel="noopener noreferrer" title="Copy entire list and open current stock">Copy list + TV ↗</a><button type="button" id="rsiGalleryTop30" title="Copy first 30 unique stocks in gallery order">Copy Top 30</button><button type="button" id="rsiGalleryExport" title="Download entire list for TradingView import">TXT</button><button type="button" id="rsiGalleryMode" aria-pressed="false" title="Switch RSI / six-month price chart">Price · 6M</button><button type="button" id="rsiGalleryScale" aria-pressed="false" title="Toggle fixed 0–100 scale">Y: Auto fit</button><button type="button" id="rsiGalleryListToggle" aria-pressed="true">Stock list</button><button type="button" id="rsiGalleryClose" aria-label="Close RSI viewer">Close ×</button></div></header><div id="rsiGalleryTransfer" role="status"></div><div id="rsiGalleryWorkspace"><aside id="rsiGalleryList" aria-label="Stocks in this scanner"><div id="rsiGalleryListHead"></div><div id="rsiGalleryListRows"></div></aside><div id="rsiGalleryPlot" tabindex="0" role="button" aria-label="Switch between RSI and price chart"></div></div><progress id="rsiGalleryProgress" aria-label="Watchlist progress"></progress><footer><button type="button" id="rsiGalleryPrev">← Previous</button><select id="rsiGallerySelect" aria-label="Jump to stock"></select><span id="rsiGalleryCount" aria-live="polite"></span><button type="button" id="rsiGalleryNext">Next →</button></footer><div class="rsi-gallery-meta rsi-gallery-help">Tap chart to switch RSI / Price · ← / → browse stocks · Esc close · Selected replay date</div>';
    document.body.append(dialog);
    const el=id=>document.getElementById(id);
    el('rsiGalleryClose').onclick=()=>dialog.close();
    el('rsiGalleryListToggle').onclick=()=>{
      const rail=el('rsiGalleryList');rail.hidden=!rail.hidden;
      el('rsiGalleryListToggle').setAttribute('aria-pressed',String(!rail.hidden));
      drawPlot(true);
    };
    el('rsiGalleryTv').onclick=()=>{
      const list=items.slice(), txt=tvList(list), status=el('rsiGalleryTransfer');
      status.textContent='Copying list…';
      copyList(txt).then(ok=>{status.textContent=ok?'Copied '+list.length+' stocks in displayed order. TradingView opens the selected stock.':'Clipboard unavailable. Use TXT to import the list into TradingView.';});
    };
    el('rsiGalleryTop30').onclick=()=>{const list=top30Copy.pick(items.map(r=>r.symbol).filter(s=>stockEligibility.allowed(s)));if(!list.length)return;copyList(list.join(',')).then(ok=>{el('rsiGalleryTransfer').textContent=ok?'Copied '+list.length+' stocks.':'Clipboard unavailable. Use TXT export.';});};
    el('rsiGalleryExport').onclick=()=>{exportList(items);el('rsiGalleryTransfer').textContent='TXT export requested. In TradingView use Watchlist → Upload list.';};
    el('rsiGalleryScale').onclick=()=>{
      fixedScale=!fixedScale;
      el('rsiGalleryScale').textContent=fixedScale?'Y: 0–100':'Y: Auto fit';
      el('rsiGalleryScale').setAttribute('aria-pressed',String(fixedScale));
      drawPlot(true);
    };
    const plot=el('rsiGalleryPlot');
    el('rsiGalleryMode').onclick=toggleMode;
    plot.onclick=toggleMode;
    plot.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();e.stopPropagation();toggleMode();}});
    new ResizeObserver(()=>{if(dialog.open)drawPlot();}).observe(plot);
    el('rsiGalleryPrev').onclick=()=>move(-1);
    el('rsiGalleryNext').onclick=()=>move(1);
    el('rsiGallerySelect').onchange=e=>{index=Number(e.target.value);draw();};
    dialog.addEventListener('keydown',e=>{
      if(e.target.tagName==='SELECT') return;
      if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();move(e.key==='ArrowLeft'?-1:1);}
    });
    dialog.addEventListener('click',e=>{
      if(e.target!==dialog)return;
      const b=dialog.getBoundingClientRect();
      if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)dialog.close();
    });
    dialog.addEventListener('close',()=>{plotRequest++;lastSize='';if(opener?.isConnected)opener.focus({preventScroll:true});});
  }
  function toggleMode(){
    chartMode=chartMode==='rsi'?'price':'rsi';
    const mode=document.getElementById('rsiGalleryMode'),scale=document.getElementById('rsiGalleryScale');
    mode.textContent=chartMode==='price'?'RSI · 50/23':'Price · 6M';
    mode.setAttribute('aria-pressed',String(chartMode==='price'));
    scale.hidden=chartMode==='price';
    drawPlot(true);
  }
  function drawPlot(force=false){
    if(!items.length || !dialog.open)return;
    const plot=document.getElementById('rsiGalleryPlot');
    const width=plot.clientWidth,height=Math.max(140,plot.clientHeight-(chartMode==='price'?46:26));
    if(!width)return;
    const symbol=items[index].symbol,mode=chartMode;
    const size=[width,height,symbol,date,mode,fixedScale].join('|');
    if(!force&&lastSize===size)return;
    lastSize=size;
    const request=++plotRequest;
    if(mode==='rsi'){
      plot.innerHTML=rsiMiniChart(symbol,date,true,{width,height},fixedScale);
      return;
    }
    plot.innerHTML='<div class="rsi-mini-note">Loading local six-month price chart…</div>';
    Promise.resolve().then(()=>priceChart.chart(symbol,date,{width,height})).then(html=>{
      if(request===plotRequest&&dialog.open&&chartMode==='price')plot.innerHTML=html;
    }).catch(err=>{
      if(request!==plotRequest||!dialog.open||chartMode!=='price')return;
      const note=document.createElement('div');note.className='rsi-mini-note';note.textContent=err.message+' · Tap to return to RSI.';plot.replaceChildren(note);
    });
  }
  function draw(){
    const item=items[index], el=id=>document.getElementById(id);
    el('rsiGalleryTitle').textContent=item.symbol;
    el('rsiGalleryTv').href=tvUrl(item.symbol);
    el('rsiGalleryTransfer').textContent='';
    el('rsiGalleryMeta').textContent=label+' · '+date+(item.rs?' · RS '+item.rs:'')+(item.missing?' · Not ranked in selected snapshot':'');
    drawPlot(true);
    el('rsiGalleryCount').textContent=(index+1)+' / '+items.length;
    el('rsiGalleryProgress').max=items.length;
    el('rsiGalleryProgress').value=index+1;
    el('rsiGallerySelect').value=String(index);
    const list=el('rsiGalleryListRows'),active=list.children[index];
    for(const button of list.children)button.setAttribute('aria-current',String(button===active));
    if(active&&!el('rsiGalleryList').hidden){
      const top=active.offsetTop-list.offsetTop;
      if(top<list.scrollTop)list.scrollTop=top;
      else if(top+active.offsetHeight>list.scrollTop+list.clientHeight)list.scrollTop=top+active.offsetHeight-list.clientHeight;
    }
    el('rsiGalleryPrev').disabled=index===0;
    el('rsiGalleryNext').disabled=index===items.length-1;
  }
  function move(step){const next=index+step;if(next>=0&&next<items.length){index=next;draw();}}
  function open(list,symbol,from,trigger,selectedDate){
    if(!list.length)return;
    init();items=list;index=Math.max(0,items.findIndex(r=>r.symbol===symbol));
    date=selectedDate||document.getElementById('dateSelect').value;label=from;opener=trigger;
    // Preserve the selected chart type while browsing or reopening the gallery.
    const select=document.getElementById('rsiGallerySelect');
    select.replaceChildren(...items.map((item,i)=>new Option((i+1)+'. '+item.symbol,String(i))));
    const rail=document.getElementById('rsiGalleryListRows');
    document.getElementById('rsiGalleryListHead').textContent=items.length+' stocks · '+label;
    rail.replaceChildren(...items.map((item,i)=>{
      const btn=document.createElement('button');btn.type='button';btn.title=item.symbol;
      for(const [cls,txt] of [['gallery-rank',String(i+1)],['gallery-symbol',item.symbol],['gallery-rs',item.rs||'']]){
        const span=document.createElement('span');span.className=cls;span.textContent=txt;btn.append(span);
      }
      btn.onclick=()=>{index=i;draw();};return btn;
    }));
    if(!dialog.open)dialog.showModal();draw();
    document.getElementById('rsiGalleryClose').focus({preventScroll:true});
  }
  document.addEventListener('click',e=>{
    const tv=e.target.closest('#mwBody a.tv-btn');
    if(tv){
      const list=watchlist();
      copyList(tvList(list)).then(ok=>{
        const info=document.getElementById('mwInfo');
        if(info) {
          let status=document.getElementById('mwTvStatus');
          if(!status){status=document.createElement('div');status.id='mwTvStatus';status.className='sub';status.setAttribute('role','status');info.after(status);}
          status.textContent=ok?'Copied '+list.length+' watchlist stocks.':'Clipboard unavailable. Use Review RSI → TXT for TradingView import.';
        }
      });
      return;
    }
  });
  document.addEventListener('sectorrs:open-watchlist-chart',e=>{
    const d=e.detail||{};
    const list=unique((Array.isArray(d.list)?d.list:[]).filter(r=>r&&/^[A-Z0-9&_.-]+$/.test(r.symbol)&&stockEligibility.allowed(r.symbol)));
    if(list.some(r=>r.symbol===d.symbol))open(list,d.symbol,'My Watchlist · Latest',d.trigger,d.date);
  });
  function openRow(row,trigger){
    const body=row?.closest('tbody'),cfg=stockLists[body?.id];
    if(!cfg)return false;
    const item=rowItem(row,body.id);
    if(!item)return false;
    // Catch-up recommendations explain the underlying sector evidence by
    // default. Explicit RSI chart thumbnails still open the ranked gallery.
    if(body.id==='scBody'&&!trigger?.closest?.('.rsi-open')){
      const why=row.querySelector('[data-catchup-reason]');
      if(why){why.click();return true;}
    }
    const list=rows(body.id);
    const name=body.id==='stockBody'?(document.getElementById('stockTitle')?.textContent||cfg.label):cfg.label;
    const selectedDate=cfg.date?document.getElementById(cfg.date)?.value:undefined;
    open(list,item.symbol,name,trigger||row,selectedDate);return true;
  }
  // Capture the stock row before legacy inline TradingView row handlers.
  // Explicit buttons, links, controls, and details retain their own actions.
  document.addEventListener('click',e=>{
    const target=e.target;
    if(!target?.closest)return;
    const thumb=target.closest('.rsi-open');
    if(!thumb&&target.closest('button,a,input,select,textarea,label,summary,details,[contenteditable="true"]'))return;
    const row=target.closest('tr');
    if(!row||!stockLists[row.closest('tbody')?.id])return;
    if(openRow(row,thumb||row)){e.preventDefault();e.stopPropagation();}
  },true);
  document.addEventListener('keydown',e=>{
    if((e.key==='Enter'||e.key===' ')&&e.target?.matches?.('tr.gallery-stock-row')){
      if(openRow(e.target,e.target))e.preventDefault();
    }
  });
  document.addEventListener('DOMContentLoaded',()=>{
    function mark(body,id){
      for(const row of body.rows){
        if(!rowItem(row,id))continue;
        row.classList.add('gallery-stock-row');row.tabIndex=0;
        row.title=id==='scBody'?'Explain why this stock is suggested; click RSI thumbnail for chart':'Open chart and ranked stock list from this box';
      }
    }
    // Modules may mount later in the same DOMContentLoaded dispatch.
    queueMicrotask(()=>{
      for(const id of Object.keys(stockLists)){
        const body=document.getElementById(id);if(!body)continue;
        mark(body,id);new MutationObserver(()=>mark(body,id)).observe(body,{childList:true});
      }
    });
  });
  document.addEventListener('DOMContentLoaded',()=>{
    const copy=document.getElementById('mwCopy');
    if(!copy)return;
    const review=document.createElement('button');
    review.type='button';review.textContent='Review Charts →';review.className='primary';
    review.onclick=()=>{
      // Flush any pending watchlist edit before reading its ranked rows.
      document.getElementById('mwSave')?.click();
      const list=watchlist();if(list.length)open(list,list[0].symbol,'My Watchlist',review);
    };
    copy.after(review);
  });
})();


/* Pattern 1: clean bullish RSI50 / EMA23 crossover. No future bars used. */
const cleanRsiScanner = (() => {
  function evaluate(gaps, end, lookback=20, maxAge=3, tolerance=0.5, maxTouches=1) {
    if(!Number.isFinite(gaps[end]) || gaps[end]<=0)return null;
    // Ignore exact equality for sign transitions, but count it in touch episodes.
    let cross=-1, previous=0;
    const searchStart=Math.max(0,end-maxAge-lookback-1);
    for(let i=searchStart;i<=end;i++){
      const v=gaps[i];
      if(!Number.isFinite(v)){previous=0;continue;}
      const sign=Math.sign(v);
      if(!sign)continue;
      if(previous<0&&sign>0)cross=i;
      previous=sign;
    }
    if(cross<0||end-cross>maxAge||cross-lookback<0)return null;
    const start=cross-lookback;
    const segment=gaps.slice(start,end+1);
    if(segment.some(v=>!Number.isFinite(v)))return null;
    let transitions=0, lastSign=0, touches=0, inTouch=false;
    for(let i=start;i<=end;i++){
      const v=gaps[i], sign=Math.sign(v);
      if(sign&&lastSign&&sign!==lastSign)transitions++;
      if(sign)lastSign=sign;
      // Exclude the immediate crossover zone (one bar either side).
      const touching=Math.abs(i-cross)>1&&Math.abs(v)<=tolerance;
      if(touching&&!inTouch)touches++;
      inTouch=touching;
    }
    if(transitions!==1||gaps[start]>=0||touches>maxTouches)return null;
    // Prefer a steadily narrowing gap on approach; quantized noise <=0.1 is ignored.
    let reversals=0;
    for(let i=Math.max(start+1,cross-5);i<=cross;i++){
      if(gaps[i]<gaps[i-1]-0.100001)reversals++;
    }
    return {cross,age:end-cross,touches,reversals,gap:gaps[end]};
  }
  function scan(raw, date, cfg, universe=null) {
    const end=raw.dates.indexOf(date), rows=[];
    if(end<0)return rows;
    const start=Math.max(0,end-cfg.lookback-cfg.maxAge-1);
    for(const [symbol,encoded] of Object.entries(raw.series)){
      if(!stockEligibility.allowed(symbol)||(universe&&!universe.has(symbol)))continue;
      try {
        const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
        if(bytes.length!==raw.dates.length*4)continue;
        const view=new DataView(bytes.buffer),gaps=new Array(end-start+1);
        for(let i=start;i<=end;i++){
          const a=view.getUint16(i*4,true), b=view.getUint16(i*4+2,true);
          gaps[i-start]=a<=1000&&b<=1000?(a-b)/10:NaN;
        }
        const found=evaluate(gaps,end-start,cfg.lookback,cfg.maxAge,cfg.tolerance,cfg.maxTouches);
        if(found)rows.push({symbol,...found,crossDate:raw.dates[start+found.cross]});
      }catch(_){/* malformed individual series must not break the scanner */}
    }
    rows.sort((a,b)=>a.touches-b.touches||a.reversals-b.reversals||a.age-b.age||a.symbol.localeCompare(b.symbol));
    return rows;
  }
  function mount(){
    if(document.body?.dataset.strategyGFocus==='true')return;
    const hint=document.getElementById('hint');
    if(!hint)return;
    const toggle=document.createElement('button');
    toggle.type='button';toggle.className='primary';toggle.textContent='Clean RSI Cross ▸';
    hint.before(toggle);
    const panel=document.createElement('section');
    panel.id='cleanRsiPanel';panel.className='card';panel.hidden=true;panel.style.marginBottom='14px';
    panel.innerHTML='<div class="mini-hdr"><h3 style="font-size:16px">RSI Pattern 1 · Clean Bullish Crossover</h3><button id="cleanRsiCopy" class="primary" style="margin-left:auto">Copy TV</button><button id="cleanRsiCollapse">Collapse</button></div><div class="mini-hdr"><label>Cross within <select id="cleanRsiAge"><option value="0">Today</option><option value="1">1 session</option><option value="3" selected>3 sessions</option><option value="5">5 sessions</option></select></label><label>Clean history <select id="cleanRsiLookback"><option value="10">10 bars</option><option value="20" selected>20 bars</option><option value="30">30 bars</option><option value="40">40 bars</option></select></label><label>Extra touches ≤ <select id="cleanRsiTouches"><option value="0">0 · Strict</option><option value="1" selected>1</option><option value="2">2</option><option value="3">3</option></select></label><label>Touch distance <select id="cleanRsiTolerance"><option value="0.3">0.3 RSI</option><option value="0.5" selected>0.5 RSI</option><option value="1">1.0 RSI</option></select></label><label>Universe <select id="cleanRsiUniverse"><option value="all">All stocks</option><option value="watch">My Watchlist</option></select></label><button id="cleanRsiScan" type="button">Scan</button></div><div id="cleanRsiInfo" class="sub" aria-live="polite"></div><div style="max-height:500px;overflow:auto"><table><thead><tr><th>#</th><th>Stock / RSI chart</th><th>RS</th><th>Cross date</th><th>Sessions ago</th><th>Extra touches</th><th>Approach reversals</th><th>RSI − EMA</th><th>Chart</th></tr></thead><tbody id="cleanRsiBody"></tbody></table></div><div class="sub" style="margin:10px 0 0">One bullish sign change from below to above, no other crossing during the selected pre-cross window or since the cross. Touches are separate near-EMA episodes outside the immediate crossover zone (±1 session). Ranked by fewest touches, fewest approach reversals, then newest signal. Pattern match only; not a measured return forecast.</div>';
    document.getElementById('actionBar').after(panel);
    const el=id=>document.getElementById(id);
    let visible=[];
    const add=(tr,txt)=>{const td=tr.insertCell();td.textContent=txt;return td};
    function render(){
      const raw=window.RS_DATA?.rsi_charts,date=document.getElementById('dateSelect').value;
      const body=el('cleanRsiBody');body.replaceChildren();visible=[];
      if(!raw||raw.version!==1){el('cleanRsiInfo').textContent='RSI history is unavailable. Rebuild data using the existing cache.';el('cleanRsiCopy').textContent='Copy TV (0)';return;}
      const cfg={lookback:Number(el('cleanRsiLookback').value),maxAge:Number(el('cleanRsiAge').value),maxTouches:Number(el('cleanRsiTouches').value),tolerance:Number(el('cleanRsiTolerance').value)};
      const universe=el('cleanRsiUniverse').value==='watch'?new Set((el('mwInput')?.value||'').toUpperCase().split(/[\s,;]+/).map(s=>s.replace(/^NSE:/,'').replace(/\.NS$/,'' )).filter(Boolean)):null;
      visible=scan(raw,date,cfg,universe);
      const rs=new Map((window.RS_DATA.snapshots?.[date]||[]).flatMap(sec=>(sec[6]||[]).map(st=>[st[0],st[1]])));
      el('cleanRsiInfo').textContent=date+' · '+visible.length+' matches · '+(universe?universe.size+' watchlist symbols':Object.keys(raw.series).length+' cached stocks')+' · Cleanest first';
      el('cleanRsiCopy').textContent='Copy TV ('+visible.length+')';
      for(const [i,r] of visible.entries()){
        const tr=body.insertRow();add(tr,i+1);
        const td=tr.insertCell(),name=document.createElement('strong');name.textContent=r.symbol;td.append(name);td.insertAdjacentHTML('beforeend',rsiMiniChart(r.symbol,date));
        add(tr,rs.has(r.symbol)?rs.get(r.symbol).toFixed(1):'—');
        add(tr,r.crossDate);add(tr,r.age);add(tr,r.touches);add(tr,r.reversals);add(tr,'+'+r.gap.toFixed(1));
        const tv=document.createElement('a');tv.className='tv-btn';tv.target='_blank';tv.rel='noopener noreferrer';tv.textContent='TV ↗';tv.href='https://www.tradingview.com/chart/?symbol='+encodeURIComponent('NSE:'+r.symbol);add(tr,'').append(tv);
      }
      if(!visible.length){const td=body.insertRow().insertCell();td.colSpan=9;td.textContent='No matches on this replay date. Try more sessions, fewer clean-history bars, or allow an extra touch.';}
    }
    function setOpen(open){panel.hidden=!open;toggle.textContent=open?'Clean RSI Cross ▾':'Clean RSI Cross ▸';toggle.setAttribute('aria-expanded',String(open));if(open)render();}
    toggle.setAttribute('aria-controls',panel.id);toggle.setAttribute('aria-expanded','false');toggle.onclick=()=>setOpen(panel.hidden);el('cleanRsiCollapse').onclick=()=>setOpen(false);
    ['cleanRsiAge','cleanRsiLookback','cleanRsiTouches','cleanRsiTolerance','cleanRsiUniverse'].forEach(id=>el(id).onchange=render);
    el('cleanRsiScan').onclick=render;
    el('cleanRsiCopy').onclick=async()=>{const txt=visible.map(r=>'NSE:'+r.symbol).join(',');if(!txt)return;try{await navigator.clipboard.writeText(txt);el('cleanRsiCopy').textContent='Copied '+visible.length;}catch(_){window.prompt('Copy TradingView symbols',txt);}};
    const before=renderDate;renderDate=function(...args){const out=before.apply(this,args);if(!panel.hidden)render();return out;};
  }
  document.addEventListener('DOMContentLoaded',mount);
  return {evaluate,scan};
})();
