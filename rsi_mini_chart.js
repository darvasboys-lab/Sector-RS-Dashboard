/* Daily RSI(50) and EMA(23) of RSI, anchored to the selected replay date. */
const rsiMiniChart = (() => {
  let source, dates, decoded = new Map();
  function chart(symbol, date, large = false) {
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
    const start = Math.max(0, end - raw.bars + 1);
    const read = (i, line) => {
      const v = view.getUint16(i * 4 + line * 2, true);
      return v <= 1000 ? v / 10 : null;
    };
    const last = [read(end, 0), read(end, 1)];
    if (last.some(v => v === null)) return empty;
    const W = large ? 960 : 160, H = large ? 430 : 64;
    const left = large ? 48 : 4, right = large ? 30 : 4;
    const top = large ? 20 : 4, bottom = large ? 40 : 4;
    const x = i => left + (W-left-right) * (i-start) / Math.max(1,end-start);
    const y = v => top + (H-top-bottom) * (100-v)/100;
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
    const guides = [30,50,70].map(v => `<line x1="${left}" x2="${W-right}" y1="${y(v)}" y2="${y(v)}" stroke="#485361" stroke-dasharray="${large?"6 6":"3 3"}"/>`).join("");
    const axes = large ? [0,30,50,70,100].map(v=>`<text x="${left-9}" y="${y(v)+5}" text-anchor="end" fill="#8b949e" font-size="14">${v}</text>`).join("") + [...new Set([start,Math.round(start+(end-start)/2),end])].map(i=>`<text x="${x(i)}" y="${H-12}" text-anchor="${i===start?"start":i===end?"end":"middle"}" fill="#8b949e" font-size="14">${raw.dates[i]}</text>`).join("") : "";
    const svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Daily RSI 50 and EMA 23, last ${end-start+1} bars through ${date}">${guides}${axes}<path d="${path(0)}" fill="none" stroke="#a78bfa" stroke-width="${large?3:1.7}"/><path d="${path(1)}" fill="none" stroke="#f5b942" stroke-width="${large?2.5:1.5}"/><circle cx="${x(end)}" cy="${y(last[0])}" r="${large?5:2}" fill="#a78bfa"/><circle cx="${x(end)}" cy="${y(last[1])}" r="${large?5:2}" fill="#f5b942"/></svg>`;
    const values = `<div class="rsi-mini-values"><span>RSI50 ${last[0].toFixed(1)}</span><span>EMA23 ${last[1].toFixed(1)}</span></div>`;
    return large ? `<div class="rsi-large-chart">${svg}${values}</div>` : `<button type="button" class="rsi-mini rsi-open" title="Open large RSI chart" aria-label="Open large RSI chart">${svg}${values}</button>`;
  }
  return chart;
})();

/* RSI gallery: rank order is taken from the actual visible table. */
(() => {
  const css = document.createElement('style');
  css.textContent = `
    button.rsi-open { display:block; text-align:left; padding:0; border:0; background:transparent; cursor:zoom-in; }
    button.rsi-open:hover svg, button.rsi-open:focus-visible svg { border-color:#a78bfa; }
    #rsiGallery { box-sizing:border-box; width:min(1100px,96vw); max-width:96vw; max-height:94vh; overflow:auto; border:1px solid #30363d; border-radius:14px; padding:clamp(12px,2vw,24px); background:#161b22; color:#e6edf3; }
    #rsiGallery::backdrop { background:rgba(0,0,0,.76); }
    #rsiGallery header, #rsiGallery footer { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:10px; }
    #rsiGallery h2 { font-size:clamp(20px,3vw,30px); margin:0; }
    #rsiGallery button { min-height:44px; padding:8px 15px; font-weight:600; }
    #rsiGallery button:disabled { opacity:.35; cursor:default; }
    #rsiGallery .rsi-large-chart svg { display:block; width:100%; max-height:58vh; background:#0d1117; border:1px solid #30363d; border-radius:8px; box-sizing:border-box; }
    #rsiGallery .rsi-mini-values { font-size:15px; gap:20px; padding:12px 0; }
    #rsiGallery .rsi-mini-note { font-size:15px; padding:48px 0; text-align:center; }
    #rsiGallery .rsi-gallery-meta { color:#8b949e; font-size:13px; margin:8px 0 14px; }
    #rsiGallery progress { width:100%; height:6px; accent-color:#a78bfa; margin:12px 0; }
    #rsiGallery select { max-width:100%; }
  `;
  document.head.append(css);
  function rows(id) {
    const body = document.getElementById(id);
    return body ? Array.from(body.rows).filter(r=>r.cells.length>=9).map(r=>({
      symbol:(r.cells[1].querySelector('strong')?.textContent || r.cells[1].firstChild?.textContent || '').trim(),
      rs:r.cells[id==='mwBody'?3:2].textContent.trim()
    })).filter(r=>r.symbol) : [];
  }
  function watchlist() {
    const ranked=rows('mwBody');
    const seen=new Set(ranked.map(r=>r.symbol));
    const raw=document.getElementById('mwInput')?.value || '';
    raw.toUpperCase().split(/[\s,;]+/).map(s=>s.replace(/^NSE:/,'').replace(/\.NS$/,'')).filter(s=>/^[A-Z0-9&_-]+$/.test(s)).forEach(s=>{
      if(!seen.has(s)){seen.add(s);ranked.push({symbol:s,rs:'',missing:true});}
    });
    return ranked;
  }
  let dialog, items=[], index=0, date='', label='', opener;
  function init() {
    if(dialog) return;
    dialog=document.createElement('dialog');
    dialog.id='rsiGallery';
    dialog.setAttribute('aria-labelledby','rsiGalleryTitle');
    dialog.innerHTML='<header><div><h2 id="rsiGalleryTitle"></h2><div class="rsi-gallery-meta" id="rsiGalleryMeta"></div></div><button type="button" id="rsiGalleryClose" aria-label="Close RSI viewer">Close ×</button></header><div id="rsiGalleryPlot"></div><progress id="rsiGalleryProgress" aria-label="Watchlist progress"></progress><footer><button type="button" id="rsiGalleryPrev">← Previous</button><select id="rsiGallerySelect" aria-label="Jump to stock"></select><span id="rsiGalleryCount" aria-live="polite"></span><button type="button" id="rsiGalleryNext">Next →</button></footer><div class="rsi-gallery-meta">Keyboard: ← / → to browse · Esc to close · Daily RSI(50), EMA(23) of RSI · Selected replay date</div>';
    document.body.append(dialog);
    const el=id=>document.getElementById(id);
    el('rsiGalleryClose').onclick=()=>dialog.close();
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
    dialog.addEventListener('close',()=>{if(opener?.isConnected)opener.focus({preventScroll:true});});
  }
  function draw(){
    const item=items[index], el=id=>document.getElementById(id);
    el('rsiGalleryTitle').textContent=item.symbol;
    el('rsiGalleryMeta').textContent=label+' · '+date+(item.rs?' · RS '+item.rs:'')+(item.missing?' · Not ranked in selected snapshot':'');
    el('rsiGalleryPlot').innerHTML=rsiMiniChart(item.symbol,date,true);
    el('rsiGalleryCount').textContent=(index+1)+' / '+items.length;
    el('rsiGalleryProgress').max=items.length;
    el('rsiGalleryProgress').value=index+1;
    el('rsiGallerySelect').value=String(index);
    el('rsiGalleryPrev').disabled=index===0;
    el('rsiGalleryNext').disabled=index===items.length-1;
  }
  function move(step){const next=index+step;if(next>=0&&next<items.length){index=next;draw();}}
  function open(list,symbol,from,trigger){
    if(!list.length)return;
    init();items=list;index=Math.max(0,items.findIndex(r=>r.symbol===symbol));
    date=document.getElementById('dateSelect').value;label=from;opener=trigger;
    const select=document.getElementById('rsiGallerySelect');
    select.replaceChildren(...items.map((item,i)=>new Option((i+1)+'. '+item.symbol,String(i))));
    draw();if(!dialog.open)dialog.showModal();
    document.getElementById('rsiGalleryClose').focus({preventScroll:true});
  }
  document.addEventListener('click',e=>{
    const btn=e.target.closest('.rsi-open');
    if(!btn)return;
    const row=btn.closest('tr'), body=row?.closest('tbody');
    if(!body)return;
    const list=body.id==='mwBody'?watchlist():rows(body.id);
    const symbol=(row.cells[1].querySelector('strong')?.textContent || row.cells[1].firstChild?.textContent || '').trim();
    open(list,symbol,body.id==='mwBody'?'My Watchlist':'Sector stocks',btn);
  });
  document.addEventListener('DOMContentLoaded',()=>{
    const copy=document.getElementById('mwCopy');
    if(!copy)return;
    const review=document.createElement('button');
    review.type='button';review.textContent='Review RSI →';review.className='primary';
    review.onclick=()=>{
      // Flush any pending watchlist edit before reading its ranked rows.
      document.getElementById('mwSave')?.click();
      const list=watchlist();if(list.length)open(list,list[0].symbol,'My Watchlist',review);
    };
    copy.after(review);
  });
})();
