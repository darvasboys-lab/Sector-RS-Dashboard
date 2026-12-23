/* Current-universe breadth and ranked TradingView clipboard batches. */
const filteredBreadth=(()=>{
  let previousRaw,previousEligibility,previousCache,valid=false;
  function ready(){
    const raw=window.ELIGIBLE_BREADTH_DATA,elig=window.ELIGIBILITY_DATA,cache=window.RS_DATA?.price_meta?.latest_cache_date;
    if(raw!==previousRaw||elig!==previousEligibility||cache!==previousCache){
      previousRaw=raw;previousEligibility=elig;previousCache=cache;
      valid=!!(raw?.version===1&&elig?.version===1&&elig.sessions?.length===20&&raw.asof===elig.asof&&Array.isArray(raw.symbols)&&raw.symbols.length&&raw.rows&&(!cache||raw.latest_cache_date===cache));
      if(valid){const current=Object.keys(elig.items).filter(s=>stockEligibility.allowed(s)).sort();valid=current.length===raw.symbols.length&&current.every((s,i)=>s===raw.symbols[i]);}
    }
    return valid;
  }
  function row(date){return ready()?window.ELIGIBLE_BREADTH_DATA.rows[date]||null:null;}
  function regime(date){const r=row(date);return !r?'unknown':r[0]>=60?'Strong':r[0]>=45?'Selective':'Weak';}
  function count(){return ready()?window.ELIGIBLE_BREADTH_DATA.symbols.length:0;}
  return {ready,row,regime,count};
})();
const top30Copy=(()=>{
  function pick(symbols){
    const seen=new Set(),out=[];
    for(const raw of symbols){
      const s=String(raw||'').trim().toUpperCase().replace(/^NSE:/,'');
      if(!/^[A-Z0-9&_.-]+$/.test(s)||seen.has(s))continue;
      seen.add(s);out.push('NSE:'+s);if(out.length===30)break;
    }
    return out;
  }
  function tableSymbols(body,idx){
    if(!body)return [];
    return Array.from(body.rows).filter(r=>!r.hidden&&r.cells.length>=5).map(r=>{
      const cell=r.cells[idx],s=(cell?.querySelector('strong')?.textContent||cell?.firstChild?.textContent||'').trim();
      return stockEligibility.allowed(s)?s:'';
    }).filter(Boolean);
  }
  function mount(){
    const configs=[['mwCopy','mwBody',1],['copyTvBtn','stockBody',1],['prCopyBtn','prDivBody',0],
      ['e20Copy','e20Body',1],['cleanRsiCopy','cleanRsiBody',1],['rlCopy','rlBody',1],
      ['trCopy','trBody',1],['scCopy','scBody',1],['msCopy','msBody',1],[null,'msPlanBody',1]];
    for(const [anchor,id,idx] of configs){
      const body=document.getElementById(id);if(!body)continue;
      const button=document.createElement('button');button.type='button';button.textContent='Copy Top 30';
      button.style.cssText='font-size:11px;padding:4px 8px;white-space:nowrap;margin-left:5px';
      button.title='Copy up to 30 unique eligible stocks in current displayed order';
      const a=anchor&&document.getElementById(anchor);
      if(a)a.after(button);else body.closest('table').parentElement.before(button);
      const refresh=()=>{const n=pick(tableSymbols(body,idx)).length;button.disabled=!n;button.title='Copy '+n+' stocks in current displayed order (max 30)';};
      button.onclick=async()=>{const list=pick(tableSymbols(body,idx));if(!list.length)return;
        try{await navigator.clipboard.writeText(list.join(','));button.textContent='Copied '+list.length;setTimeout(()=>button.textContent='Copy Top 30',1500);}
        catch(_){window.prompt('Copy up to 30 TradingView symbols',list.join(','));}};
      new MutationObserver(refresh).observe(body,{childList:true});refresh();
    }
  }
  return {pick,mount};
})();

/* Daily breadth, aligned to the same closing snapshot as the Home score. */
const tmBreadthTrend=(()=>{
 const valid=v=>Number.isFinite(v)&&v>=0&&v<=100;
 const day=d=>new Date(d+'T00:00:00Z').toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'});
 const colour=x=>x>0?'#057655':x<0?'#b43d53':'#516d66';
 function series(end,limit){
   if(!end||!filteredBreadth.ready())return [];
   const rows=window.ELIGIBLE_BREADTH_DATA.rows;
   const dates=new Set(Object.keys(rows));
   for(const pair of window.RS_DATA?.daily_dates||[])dates.add(pair[0]);
   const out=[];
   for(const d of [...dates].filter(d=>/^\d{4}-\d{2}-\d{2}$/.test(d)&&d<=end).sort().reverse()){
     const v=rows[d]?.[0];
     if(!valid(v))break;
     out.unshift({d,v});if(out.length===limit)break;
   }
   return out.at(-1)?.d===end?out:[];
 }
 function change(points){
   if(points.length<2)return null;
   const diff=points.at(-1).v-points.at(-2).v;
   const amount=Math.abs(diff)<.05&&diff!==0?'<0.1':Math.abs(diff).toFixed(1);
   return {diff,text:(diff>0?'↑ ':diff<0?'↓ ':'→ ')+amount};
 }
 let span=10;
 function mount(){
   const bar=document.getElementById('breadthBar');
   if(!bar)return;
   const style=document.createElement('style');
   style.textContent=`
   #tmBreadthTrend{display:none}
   body[data-tm-page=breadth] #breadthBar>#tmBreadthTrend{display:block!important;grid-column:1/-1!important;min-width:0;box-sizing:border-box;border-radius:19px;background:linear-gradient(155deg,#f6fcf9,#fff 62%);border:1px solid #dbe9e2;padding:15px;text-align:left;font:500 12px/1.45 system-ui,sans-serif;font-variant-numeric:tabular-nums;color:#183e35}
   #tmBreadthTrend .btRow{display:flex;align-items:center;justify-content:space-between;gap:5px}
   #tmBreadthTrend .btMuted{color:#5c766f;font-size:11px}
   #tmBreadthTrend .btTabs{display:flex;border-radius:14px;background:#eaf2ee;padding:3px}
   #tmBreadthTrend button{font:700 11px system-ui;padding:8px 10px;border-radius:11px;color:#4e675f;background:transparent;box-shadow:none;border:0;min-width:0;min-height:0;cursor:pointer}
   #tmBreadthTrend button[aria-pressed=true]{background:#164337;color:white}
   #tmBreadthTrend .btPlot{touch-action:pan-y;cursor:crosshair;max-width:620px;margin:6px auto 0}
   #tmBreadthTrend svg{display:block;width:100%;height:auto}
   #tmBreadthTrend .btFoot{border-top:1px solid #e4eee9;padding-top:10px;flex-wrap:wrap}
   `;
   document.head.append(style);
   function sync(){
     if(document.body.dataset.tmPage!=='breadth')return;
     const end=document.getElementById('dateSelect')?.value;
     const old=bar.querySelector('#tmBreadthTrend');
     if(old&&old.dataset.end===end)return;
     old?.remove();
     const history=series(end,20);
     if(!history.length)return;
     const card=document.createElement('div');card.id='tmBreadthTrend';card.dataset.end=end;
     const last=history.at(-1),prev=history.at(-2),move=change(history);
     const ink=colour(move?.diff);
     card.innerHTML=`<div class="btRow"><b style="letter-spacing:1.2px;font-size:10px;color:#58756b">BREADTH TREND</b><div class="btTabs">${[5,10,20].map(n=>'<button type="button" data-span="'+n+'" aria-label="'+n+' trading sessions">'+n+'D</button>').join('')}</div></div>
       <div style="display:flex;align-items:center;gap:10px"><b style="font-size:37px;letter-spacing:-1.8px;color:#163e34">${last.v.toFixed(1)}</b>
       ${move?`<b style="color:${ink};background:${ink}12;border-radius:14px;padding:4px 9px">${move.text} pts</b>`:''}</div>
       <div class="btMuted">${day(last.d)} close${prev?' · '+prev.v.toFixed(1)+' on '+day(prev.d):' · Previous session unavailable'}</div>
       <div class="btPlot"></div><div class="btRow btFoot btMuted"></div>`;
     const plot=card.querySelector('.btPlot'),foot=card.querySelector('.btFoot');
     function draw(){
       const data=history.slice(-span),n=data.length;
       card.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',Number(b.dataset.span)===span));
       if(n<2){plot.textContent='More closing scores are needed to plot a trend.';return}
       const vals=data.map(p=>p.v),lo=Math.max(0,Math.floor((Math.min(...vals)-3)/10)*10),hi=Math.min(100,Math.ceil((Math.max(...vals)+3)/10)*10);
       const x=i=>30+272*i/(n-1),y=v=>15+112*(hi-v)/(hi-lo);
       const pts=vals.map((v,i)=>x(i)+','+y(v)),axis=[lo,(lo+hi)/2,hi];
       const ticks=[0,Math.floor((n-1)/2),n-1];
       plot.innerHTML=`<svg viewBox="0 0 326 157" aria-hidden="true"><defs><linearGradient id="btWash" x2="0" y2="1"><stop stop-color="#0f9570" stop-opacity=".21"/><stop offset="1" stop-color="#0f9570" stop-opacity=".015"/></linearGradient></defs>
       ${axis.map(v=>`<path d="M30 ${y(v)}H302" stroke="#dce9e2" stroke-dasharray="3 4"/><text x="20" y="${y(v)+3}" text-anchor="end" font-size="10" fill="#71877f">${v}</text>`).join('')}
       <polygon points="30,127 ${pts.join(' ')} 302,127" fill="url(#btWash)"/>
       <polyline points="${pts.join(' ')}" stroke="#187c64" stroke-width="2.2" stroke-linejoin="round" fill="none"/>
       <polyline points="${pts.slice(-2).join(' ')}" stroke="${ink}" stroke-width="3" fill="none"/>
       ${vals.map((v,i)=>`<circle cx="${x(i)}" cy="${y(v)}" r="${i===n-1?5:3.1}" stroke="white" stroke-width="1.5" fill="${i===n-1?ink:'#187c64'}"/>`).join('')}
       ${[...new Set(ticks)].filter(i=>n>3||i!==1||n===2).map(i=>`<text x="${x(i)}" y="148" font-size="10" fill="#5c756e" text-anchor="middle">${day(data[i].d)}</text>`).join('')}
       <line y1="8" y2="127" stroke="#98732f" stroke-dasharray="3 3"/><circle r="7" fill="none" stroke="#b58c43" stroke-width="1.2"/></svg>`;
       plot.tabIndex=0;plot.setAttribute('role','slider');plot.setAttribute('aria-label','Inspect closing breadth');
       plot.setAttribute('aria-valuemin',1);plot.setAttribute('aria-valuemax',n);
       let idx;
       function inspect(i){
         idx=Math.max(0,Math.min(n-1,i));
         const p=data[idx],line=plot.querySelector('line'),ring=plot.querySelector('circle:last-child');
         for(const k of ['x1','x2'])line.setAttribute(k,x(idx));
         ring.setAttribute('cx',x(idx));ring.setAttribute('cy',y(p.v));
         const label=day(p.d)+' · '+p.v.toFixed(1);
         plot.setAttribute('aria-valuenow',idx+1);plot.setAttribute('aria-valuetext',label);
         foot.innerHTML=`<b style="color:#184c41">${label}</b><span>${n} sessions · Low ${Math.min(...vals).toFixed(1)} · High ${Math.max(...vals).toFixed(1)}</span>`;
       }
       inspect(n-1);
       plot.onpointerdown=plot.onpointermove=e=>{if(e.type==='pointermove'&&!e.buttons&&e.pointerType!=='mouse')return;const box=plot.getBoundingClientRect();inspect(Math.round(((e.clientX-box.left)*326/box.width-30)/272*(n-1)))};
       plot.onkeydown=e=>{if(['ArrowRight','ArrowLeft'].includes(e.key)){e.preventDefault();inspect(idx+(e.key==='ArrowLeft'?-1:1))}};
     }
     card.querySelectorAll('button').forEach(b=>b.onclick=()=>{span=Number(b.dataset.span);draw()});
     draw();bar.prepend(card);
   }
   new MutationObserver(sync).observe(document.body,{attributes:true,attributeFilter:['data-tm-page']});
   new MutationObserver(sync).observe(bar,{childList:true});sync();
 }
 if(typeof document!=='undefined'&&typeof MutationObserver!=='undefined'){
   if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount,{once:true});else mount();
 }
 return {series,change};
})();
