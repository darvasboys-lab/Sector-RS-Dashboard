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

/* Session-close breadth. Keep the original score node for the Home shortcut. */
;(()=>{
 if(typeof document==='undefined'||typeof MutationObserver==='undefined')return;
 const css=`
 #tmAtlas{display:none}
 body[data-tm-page=breadth] #breadthBar>#tmAtlas{display:grid!important;grid-column:1/-1!important;gap:14px;min-width:0;text-align:left;color:#173c35;font:500 13px/1.4 system-ui,sans-serif;font-variant-numeric:tabular-nums}
 body[data-tm-page=breadth] #breadthBar>#tmAtlas~:is(.b-score-box,.b-stack){display:none!important}
 #tmAtlas *{box-sizing:border-box}
 #tmAtlas section{min-width:0;border:1px solid #dce8e3;border-radius:21px;background:linear-gradient(145deg,#f8fffb,#fff 65%);padding:16px;box-shadow:0 5px 18px #15453208}
 #tmAtlas .baRow{display:flex;justify-content:space-between;align-items:center;gap:6px}
 #tmAtlas .baCap{font-size:10px;font-weight:800;letter-spacing:1.4px;color:#54756c}
 #tmAtlas .baNote{font-size:11px;color:#58736c}
 #tmAtlas .baBig{font-size:36px;font-weight:750;letter-spacing:-1.6px;line-height:1.35}
 #tmAtlas .baTabs{display:flex;background:#eaf2ef;padding:3px;border-radius:13px}
 #tmAtlas button{font:inherit;color:inherit;cursor:pointer;border:none;min-width:0;min-height:0;margin:0;box-shadow:none;text-transform:none;letter-spacing:0;white-space:normal}
 #tmAtlas .baTabs button{background:none;padding:8px 10px;font-size:11px;font-weight:700;border-radius:10px}
 #tmAtlas .baTabs button[aria-pressed=true]{background:#143e36;color:white}
 #tmAtlas .baPlot{position:relative;margin:8px 0;touch-action:pan-y;cursor:crosshair}
 #tmAtlas svg{display:block;width:100%;height:auto;overflow:visible}
 #tmAtlas .baEma{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;border-top:1px solid #e4ede9;padding-top:12px;margin:12px 0}
 #tmAtlas .baEma strong{display:block;font-size:15px;margin:3px 0}
 #tmAtlas .baTrack{height:5px;border-radius:6px;background:#e6eeeb;overflow:hidden;display:flex}
 #tmAtlas .baTrack i{display:block;height:100%}
 #tmAtlas .baMap{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(84px,30%),1fr));gap:5px;margin:12px 0}
 #tmAtlas .baMap button{padding:9px 4px;border-radius:11px;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:2px;font-size:11px;font-weight:650;overflow-wrap:anywhere;min-height:76px}
 #tmAtlas .baMap strong{font-size:20px;letter-spacing:-.7px;line-height:1.15;color:inherit}
 #tmAtlas .baMap small{opacity:.9;font-size:10px}
 #tmAtlas button[aria-expanded=true]{outline:2px solid #bd8735;outline-offset:1px}
 #tmAtlas .baDetail{border:1px solid #d8e6e0;border-radius:14px;padding:12px;margin-top:10px;max-height:250px;overflow:auto}
 #tmAtlas .baDetail div{padding:5px 0}
 #tmAtlas .baLegend{height:6px;background:linear-gradient(90deg,#a7334a,#fabbb5,#efece1,#89daba,#006347);border-radius:9px;flex:1}
 #tmAtlas .baMore{width:100%;background:#eef6f2;padding:9px;border-radius:12px;font-weight:650;margin-bottom:10px}
 @media(min-width:850px){body[data-tm-page=breadth] #breadthBar>#tmAtlas{grid-template-columns:minmax(0,1fr) minmax(0,1.12fr);align-items:start}#tmAtlas .baMap{grid-template-columns:repeat(4,1fr)}}
 `;
 const pos='#087658',neg='#b83e56',flat='#60766f',tone=n=>n>0?pos:n<0?neg:flat;
 const fmt=d=>new Date(d+'T00:00:00Z').toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'});
 const safe=s=>String(s).replace(/[&<>"']/g,x=>({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[x]);
 const pct=v=>Number.isFinite(v)&&v>=0&&v<=100;
 const signed=n=>(n>0?'+':'')+n.toFixed(1);
 const palette=[['#9e314a','#fff'],['#c75160','#fff'],['#f1a299','#57242c'],['#fbe0d8','#763735'],['#efeee6','#555b4c'],['#d3f2e3','#155341'],['#88d6b5','#0c493b'],['#19805f','#fff'],['#056044','#fff']];
 let range=63;
 function sectors(date,dates){
   const prior=dates[dates.indexOf(date)-1],snap=window.RS_DATA?.snapshots;
   if(!prior||!Array.isArray(snap?.[date])||!Array.isArray(snap[prior]))return [];
   const prev=new Map(),seen=new Set(),groups=[];
   for(const sec of snap[prior])for(const st of sec[6]||[])if(Number.isFinite(st[9])&&st[9]>0)prev.set(st[0],st[9]);
   for(const sec of snap[date]){
     const rows=[];
     for(const st of sec[6]||[]){
       const s=st[0],p=st[9];
       if(seen.has(s)||!prev.has(s)||!Number.isFinite(p)||p<=0||!stockEligibility.allowed(s))continue;
       seen.add(s);rows.push([s,100*(p/prev.get(s)-1)]);
     }
     if(rows.length){
       const up=rows.filter(r=>r[1]>0).length;
       groups.push({name:sec[0],rows:rows.sort((a,b)=>b[1]-a[1]),up,share:100*up/rows.length});
     }
   }
   return groups.sort((a,b)=>b.share-a.share||b.rows.length-a.rows.length||String(a.name).localeCompare(b.name));
 }
 function draw(root,date,rows){
   const dates=Object.keys(rows).filter(d=>/^\d{4}-\d\d-\d\d$/.test(d)&&d<=date).sort();
   const r=rows[date],score=r[0],delta=r[1],regime=score>=80?'Overextended':score>=60?'Strong':score>=45?'Selective':score>=25?'Weak':'Oversold';
   const left=document.createElement('section'),right=document.createElement('section');root.append(left,right);
   left.innerHTML=`<div class="baRow"><span class="baCap">MARKET BREADTH</span><span class="baNote">${fmt(date)} ${date.slice(0,4)} · Close</span></div>
   <div class="baRow"><div><span class="baBig">${score.toFixed(1)}</span> <b>${regime}</b></div><div class="baTabs">${[[21,'1M'],[63,'3M'],[126,'6M']].map(([n,l])=>`<button type="button" data-n="${n}">${l}</button>`).join('')}</div></div>
   <div class="baRow baNote"><span style="color:${tone(delta)}">${Number.isFinite(delta)?signed(delta)+' pts in 5 sessions':'5-session change unavailable'}</span><span>${r[6]} stocks</span></div>
   <div class="baPlot" tabindex="0" role="slider" aria-label="Inspect breadth score by session"></div>
   <div class="baRow baNote"></div>
   <div class="baEma">${r.slice(2,6).map((v,i)=>`<div><span class="baNote">EMA ${[10,20,50,200][i]}</span><strong>${v.toFixed(1)}%</strong><div class="baTrack"><i style="background:${tone(v-50)};width:${v}%"></i></div></div>`).join('')}</div>
   <div class="baNote">Score averages the four percentages of stocks above each EMA. History uses today’s eligible universe.</div>`;
   const plot=left.querySelector('.baPlot');
   function chart(){
     left.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',+b.dataset.n===range));
     const days=dates.slice(-range).filter(d=>pct(rows[d]?.[0])),n=days.length;
     const X=i=>n===1?170:6+326*i/(n-1),Y=v=>128-v*1.1;
     const points=days.map((d,i)=>X(i)+','+Y(rows[d][0])).join(' ');
     plot.innerHTML=`<svg viewBox="0 0 340 144" aria-hidden="true"><defs><linearGradient id="baTint" x2="0" y2="1"><stop stop-color="#25b683" stop-opacity=".3"/><stop offset="1" stop-color="#25b683" stop-opacity="0"/></linearGradient></defs>
     ${[0,25,50,75,100].map(v=>`<path d="M6 ${Y(v)}H332" stroke="${v===50?'#a3b7ad':'#e2ede8'}" stroke-dasharray="3 4"/><text x="6" y="${Y(v)-4}" font-size="9" fill="#627f73">${v}</text>`).join('')}
     <polygon points="${X(0)},128 ${points} ${X(n-1)},128" fill="url(#baTint)"/>
     <polyline points="${points}" stroke="#098362" fill="none" stroke-width="2.4" stroke-linejoin="round"/>
     <line y1="12" y2="130" stroke="#b98b47" stroke-dasharray="3 3"/><circle r="4.7" fill="#077d5c" stroke="white" stroke-width="2"/></svg>`;
     plot.setAttribute('aria-valuemin',1);plot.setAttribute('aria-valuemax',n);
     let current;
     function inspect(i){
       current=Math.max(0,Math.min(n-1,i));const d=days[current],v=rows[d][0],x=X(current);
       const line=plot.querySelector('line'),dot=plot.querySelector('circle');
       for(const attr of ['x1','x2'])line.setAttribute(attr,x);
       dot.setAttribute('cx',x);dot.setAttribute('cy',Y(v));
       const text=fmt(d)+' · '+v.toFixed(1);
       plot.setAttribute('aria-valuenow',current+1);plot.setAttribute('aria-valuetext',text);
       plot.nextElementSibling.innerHTML=`<span>${fmt(days[0])}</span><b style="color:#056044">${text}</b><span>${fmt(days[n-1])}</span>`;
     }
     inspect(n-1);
     plot.onpointerdown=plot.onpointermove=e=>{if(e.type==='pointermove'&&!e.buttons&&e.pointerType!=='mouse')return;const box=plot.getBoundingClientRect();inspect(Math.round(((e.clientX-box.left)*340/box.width-6)/326*(n-1)))};
     plot.onkeydown=e=>{if(['ArrowRight','ArrowLeft'].includes(e.key)){e.preventDefault();inspect(current+(e.key==='ArrowLeft'?-1:1))}};
   }
   left.querySelectorAll('button').forEach(b=>b.onclick=()=>{range=+b.dataset.n;chart()});chart();
   const groups=sectors(date,dates),all=groups.flatMap(g=>g.rows),total=all.length;
   if(!total){right.textContent='Sector map unavailable. Two consecutive closing snapshots are required.';return}
   const up=all.filter(r=>r[1]>0).length,down=all.filter(r=>r[1]<0).length,even=total-up-down;
   right.innerHTML=`<div class="baRow"><span class="baCap">SECTOR HEATMAP</span><b>${(100*up/total).toFixed(1)}% advanced</b></div>
   <div class="baTrack" style="height:9px;margin:13px 0 6px"><i style="background:${pos};width:${100*up/total}%"></i><i style="background:#c7cfca;width:${100*even/total}%"></i><i style="background:${neg};width:${100*down/total}%"></i></div>
   <div class="baRow baNote"><b style="color:${pos}">↑ ${up} up</b><span>${even} flat</span><b style="color:${neg}">↓ ${down} down</b></div>
   <div class="baMap"></div><div class="baDetail" hidden></div>
   <div class="baRow baNote" style="margin:10px 0"><span>0%</span><span class="baLegend"></span><span>100% up</span></div>
   <div class="baNote">Each tile shows the share of stocks up since ${fmt(dates.at(-2))}. Tap a sector for returns. ${total} eligible stocks have both closes.</div>`;
   const map=right.querySelector('.baMap'),detail=right.querySelector('.baDetail');
   for(const g of groups){
     const b=document.createElement('button'),[bg,fg]=palette[Math.round(g.share*.08)];
     b.type='button';b.style.background=bg;b.style.color=fg;b.setAttribute('aria-expanded','false');
     b.innerHTML=`<span>${safe(g.name)}</span><strong>${Math.round(g.share)}%</strong><small>${g.up} of ${g.rows.length} up</small>`;
     b.onclick=()=>{
       const open=b.getAttribute('aria-expanded')==='false';
       map.querySelectorAll('button').forEach(t=>t.setAttribute('aria-expanded','false'));
       detail.hidden=!open;if(!open)return;
       b.setAttribute('aria-expanded','true');
       detail.innerHTML=`<b>${safe(g.name)} · Daily return</b>`+g.rows.map(([s,v])=>`<div class="baRow"><span>${safe(s)}</span><b style="color:${tone(v)}">${v>0?'+':''}${v.toFixed(2)}%</b></div>`).join('');
       detail.scrollTop=0;const cols=getComputedStyle(map).gridTemplateColumns.split(' ').length,buttons=Array.from(map.querySelectorAll('button'));buttons[Math.min(buttons.length,Math.ceil((buttons.indexOf(b)+1)/cols)*cols)-1].after(detail);detail.style.gridColumn='1/-1';
     };map.append(b);
   }
 }
 function mount(){
   const bar=document.getElementById('breadthBar');if(!bar)return;
   const style=document.createElement('style');style.textContent=css;document.head.append(style);
   function sync(){
     if(document.body.dataset.tmPage!=='breadth')return;
     const date=document.getElementById('dateSelect')?.value,old=bar.querySelector('#tmAtlas');
     if(old?.dataset.date===date)return;
     old?.remove();
     const r=date&&filteredBreadth.row(date);
     if(!Array.isArray(r)||r.length<7||![r[0],...r.slice(2,6)].every(pct)||!Number.isInteger(r[6])||r[6]<1)return;
     const root=document.createElement('div');root.id='tmAtlas';root.dataset.date=date;
     draw(root,date,window.ELIGIBLE_BREADTH_DATA.rows);bar.prepend(root);
   }
   new MutationObserver(sync).observe(document.body,{attributes:true,attributeFilter:['data-tm-page']});
   new MutationObserver(sync).observe(bar,{childList:true});sync();
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount,{once:true});else mount();
})();
