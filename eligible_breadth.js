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
 // Separate from filteredBreadth.row(), which strategy and historical replays use.
 let readings=[];
 const todayIST=()=>new Date(Date.now()+19800000).toISOString().slice(0,10);
 const latest=()=>window.ELIGIBLE_BREADTH_DATA?.latest_cache_date;
 const shown=()=>document.getElementById('dateSelect')?.value;
 function current(){
   if(!latest()||shown()!==latest())return [];
   const eligible=readings.filter(r=>r.day>=latest()&&(r.slot==='close'||(r.day===todayIST()&&r.day>latest())));
   const d=eligible.at(-1)?.day;
   return readings.filter(r=>r.day===d);
 }
 function stamp(r){return day(r.day)+' · '+(r.slot==='close'?'Close':r.slot+' IST')}
 function updateHome(){
   const a=document.getElementById('tmHomeBreadth');
   if(!a||!latest())return;
   const r=current().at(-1);
   const name=a.firstElementChild;
   if(!name)return;
   const text=(el,s)=>{if(el&&el.textContent!==s)el.textContent=s};
   if(!r){
     if(a.dataset.snapshot){
       delete a.dataset.snapshot;
       const src=document.querySelector('#breadthBar .b-score-box .b-num');
       if(src)src.textContent=src.textContent;
     }
     if(shown())name.dataset.when=day(shown())+' · Close';
     return;
   }
   a.dataset.snapshot=r.day;
   name.dataset.when=stamp(r);
   const pct=r.score.toFixed(1)+'%';
   const move=r.previous==null?null:change([{v:r.previous},{v:r.score}]);
   text(a.querySelector('strong'),pct);
   a.querySelector('i').style.width=pct;
   a.dataset.state=r.score<50?'down':'up';
   const m=a.querySelector('.btMove');
   if(m){
     m.hidden=!move;text(m,move?.text||'');
     m.style.color=colour(move?.diff);m.style.backgroundColor=colour(move?.diff)+'12';
     m.title=move?move.text+' points vs previous close':'';
   }
   a.setAttribute('aria-label','Market Breadth '+pct+' '+stamp(r)+' '+(move?.text||''));
 }
 function snapshotCard(card){
   const rows=current(),r=rows.at(-1);
   if(!r)return;
   const box=document.createElement('div');
   box.className='bsPanel';
   const diff=p=>p.previous==null?null:change([{v:p.previous},{v:p.score}]);
   const t=diff(r);
   const cells=['11:00','15:20','close'].map(k=>{
     const p=rows.find(x=>x.slot===k);
     return `<div class="${p===r?'bsLatest':''}">${k==='close'?'Close':k}<b>${p?p.score.toFixed(1)+'%':'—'}</b><small>${p?diff(p)?.text||'':''}</small></div>`;
   }).join('');
   box.innerHTML=`<div class="btRow"><b>MARKET BREADTH</b><span>${stamp(r)}</span></div>
     <div style="font-size:30px;font-weight:750">${r.score.toFixed(1)}% <small style="font-size:13px;color:${colour(t?.diff)}">${t?t.text+' pts':''}</small></div>
     <div class="bsCells">${cells}</div>
     <div class="btMuted">IST · Changes vs previous close${r.previous==null?'':' ('+r.previous.toFixed(1)+'%)'}<br>${r.count} / ${r.total} stocks with enough history · ${r.eligible} eligible<br>Published ${new Date(r.published).toLocaleTimeString('en-GB',{timeZone:'Asia/Kolkata',hour:'2-digit',minute:'2-digit'})} IST</div>
     <div class="btRow" style="margin:9px 0">${r.ema.map((x,i)=>'<div>EMA '+[10,20,50,200][i]+'<br><b>'+x.toFixed(1)+'%</b></div>').join('')}</div>
     <div class="btMuted">${rows.some(x=>x.slot!=='close')?'Intraday estimates use staggered quotes over the preceding 10 minutes. ':''}A dash means no qualifying reading. Strategy data through ${day(latest())}.</div>`;
   card.querySelector('.btFoot').after(box);
 }
 async function refreshReadings(){
   if(document.hidden||!['home','breadth'].includes(document.body.dataset.tmPage))return;
   try{
     const response=await fetch('/breadth-snapshots.json',{cache:'no-store',redirect:'error',signal:AbortSignal.timeout(8000)});
     if(!response.ok)return;
     const rows=await response.json();
     if(!Array.isArray(rows))return;
     const good=rows.filter(r=>r&&/^\d{4}-\d{2}-\d{2}$/.test(r.day)&&r.day<=todayIST()
       &&['11:00','15:20','close'].includes(r.slot)&&valid(r.score)&&(r.previous==null||valid(r.previous))
       &&r.ema?.length===4&&Array.isArray(r.ema)&&r.ema.every(valid)&&Number.isInteger(r.total)&&r.total>0
       &&Number.isInteger(r.count)&&r.count>=r.total*.95&&r.count<=r.total&&Number.isInteger(r.eligible)&&r.eligible>=r.total
       &&Date.parse(r.published)<=Date.now()+60000);
     good.sort((a,b)=>(a.day+a.slot).localeCompare(b.day+b.slot));
     readings=good;
   }catch{}
 }

 let span=10;
 // Frozen six-year study, 23 Dec 2020 to 22 Dec 2026. Upper bound
 // (exclusive except 100), completed dates, 10D return, positive baskets,
 // mean share of stocks up. Kept separate from signal and sizing inputs.
 const bands=[
   [20,59,2.31,64.4,59.3,'Very narrow participation','This range had the largest average rebound, but the basket still fell or stayed flat on roughly one in three dates.'],
   [25,44,1.06,52.3,52.9,'Low participation','The basket finished higher only a little more than half the time.'],
   [30,61,1.50,60.7,55.3,'Low participation','More than half the stocks rose on average over the following ten sessions.'],
   [35,75,1.41,66.7,53.9,'Low participation','The average gain was larger when breadth was rising. Both samples were small.'],
   [40,81,-.19,49.4,46,'Weak participation','This range had the lowest average ten-session return in the study.'],
   [45,91,.22,53.8,46.9,'Weak participation','The average basket gain was small. Fewer than half the stocks rose on average.'],
   [50,140,.48,54.3,48.1,'Mixed participation','The basket rose more often than it fell, even though fewer than half its stocks rose on average.'],
   [55,124,1.08,68.5,51.2,'Mixed participation','The average return was close to the six-year average across all ranges.'],
   [60,106,.56,53.8,47.9,'Mixed participation','This range was near the historical average score. Subsequent gains were uneven.'],
   [65,110,.41,53.6,46.9,'Broad participation','Many stocks were above their averages, but subsequent gains were modest.'],
   [70,141,1.64,70.2,54.3,'Broad participation','The basket rose on about seven out of ten dates in this range.'],
   [80,316,1.76,74.7,53.8,'Broad participation','The basket rose on about three out of four dates in this range.'],
   [100,123,1.53,76.4,51.1,'Very broad participation','High breadth did not always precede a reversal. This range had the most frequent basket gains.']
 ];
 const rangeName=i=>i===0?'below 20':i===12?'80–100':bands[i-1][0]+'–<'+bands[i][0];
 const ret=v=>(v>0?'+':'')+v.toFixed(2)+'%';
 function addStudy(guide){
   const open=document.createElement('button');
   open.type='button';
   open.className='brOpen';
   open.setAttribute('aria-haspopup','dialog');
   open.innerHTML='<svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M10 5Q6 2 1 4V16Q6 14 10 17Q14 14 19 16V4Q14 2 10 5V17"/></svg>Read full study';
   const modal=document.createElement('dialog');
   modal.className='brPaper';
   modal.setAttribute('aria-labelledby','brTitle');
   guide.append(open,modal);
   open.onclick=()=>{
     if(!modal.children.length){
       const market=[
         ["All", "1471", "56.1", "0.11", "0.57", "1.13", "2.27", "1.45", "64.1", "51.3", "53.6", "-4.05", "1.13"],
         ["0–&lt;20", "59", "14.9", "0.39", "1.54", "2.31", "5.09", "2.22", "64.4", "59.3", "59.3", "-4.21", "2.34"],
         ["20–&lt;25", "44", "22.8", "-0.17", "0.30", "1.06", "3.30", "0.41", "52.3", "52.9", "50.0", "-4.88", "1.34"],
         ["25–&lt;30", "61", "27.5", "0.01", "0.53", "1.50", "1.48", "1.76", "60.7", "55.3", "60.7", "-3.94", "1.78"],
         ["30–&lt;35", "75", "32.7", "-0.10", "0.59", "1.41", "1.98", "1.20", "66.7", "53.9", "54.7", "-4.38", "1.35"],
         ["35–&lt;40", "81", "37.4", "-0.11", "-0.04", "-0.19", "-0.68", "-0.12", "49.4", "46.0", "45.7", "-6.50", "-0.09"],
         ["40–&lt;45", "91", "42.5", "0.05", "-0.05", "0.22", "0.55", "0.45", "53.8", "46.9", "48.4", "-4.86", "0.19"],
         ["45–&lt;50", "140", "47.5", "0.04", "0.25", "0.48", "0.61", "0.34", "54.3", "48.1", "42.1", "-4.38", "0.41"],
         ["50–&lt;55", "124", "52.6", "0.05", "0.50", "1.08", "1.93", "1.12", "68.5", "51.2", "50.8", "-4.18", "1.07"],
         ["55–&lt;60", "106", "57.6", "0.07", "0.09", "0.56", "1.75", "0.40", "53.8", "47.9", "47.2", "-4.47", "0.62"],
         ["60–&lt;65", "110", "62.6", "0.03", "0.18", "0.41", "1.18", "0.42", "53.6", "46.9", "43.6", "-4.21", "0.44"],
         ["65–&lt;70", "141", "67.4", "0.24", "0.91", "1.64", "2.81", "1.86", "70.2", "54.3", "60.3", "-2.84", "1.56"],
         ["70–&lt;80", "316", "74.9", "0.26", "0.99", "1.76", "3.67", "2.49", "74.7", "53.8", "63.3", "-2.86", "1.70"],
         ["80-100", "123", "83.9", "0.20", "0.81", "1.53", "3.65", "2.11", "76.4", "51.1", "55.3", "-3.17", "1.52"],
         ["2020", "6", "82.6", "0.76", "4.09", "6.90", "3.93", "6.64", "100.0", "79.7", "100.0", "5.63", "6.07"],
         ["2021", "248", "66.9", "0.23", "1.12", "2.29", "4.68", "2.82", "73.4", "54.5", "60.9", "-2.98", "2.30"],
         ["2022", "248", "51.6", "0.06", "0.26", "0.45", "0.88", "1.43", "62.9", "49.9", "55.2", "-5.76", "0.43"],
         ["2023", "245", "63.7", "0.20", "1.03", "2.12", "4.43", "2.71", "77.6", "57.9", "71.4", "-2.20", "2.13"],
         ["2024", "246", "61.5", "0.13", "0.64", "1.16", "2.03", "1.14", "63.0", "50.9", "49.6", "-4.17", "1.12"],
         ["2025", "249", "45.4", "0.01", "0.05", "0.09", "0.17", "0.15", "51.0", "46.9", "43.8", "-4.33", "0.12"],
         ["2026", "229", "46.4", "0.04", "0.20", "0.52", "1.29", "0.24", "55.5", "47.0", "38.9", "-4.64", "0.53"],
         ["0–25 up", "20", "21.3", "-0.20", "-0.89", "1.77", "4.91", "1.49", "50.0", "56.4", "50.0", "-4.10", "2.06"],
         ["0–25 down", "83", "17.5", "0.24", "1.47", "1.78", "4.18", "2.00", "61.4", "56.6", "56.6", "-4.99", "1.88"],
         ["25–45 up", "104", "36.7", "0.06", "0.05", "0.51", "0.40", "0.66", "57.7", "49.4", "52.9", "-5.60", "0.49"],
         ["25–45 down", "204", "35.3", "-0.08", "0.30", "0.73", "0.94", "0.76", "56.9", "50.4", "51.0", "-4.87", "0.82"],
         ["45–60 up", "164", "52.3", "0.16", "0.46", "0.48", "1.09", "0.43", "56.7", "47.5", "42.7", "-4.50", "0.26"],
         ["45–60 down", "205", "51.9", "-0.04", "0.15", "0.89", "1.61", "1.02", "60.5", "50.4", "49.8", "-4.31", "1.04"],
         ["60–80 up", "322", "71.3", "0.32", "0.88", "1.27", "3.07", "1.73", "64.3", "51.2", "52.5", "-3.22", "1.08"],
         ["60–80 down", "244", "69.8", "0.06", "0.72", "1.71", "2.85", "2.17", "76.2", "54.2", "66.8", "-2.74", "1.85"],
         ["80–100 up", "100", "84.0", "0.19", "0.81", "1.48", "3.47", "2.00", "77.0", "51.0", "55.0", "-2.66", "1.45"],
         ["80–100 down", "23", "83.4", "0.23", "0.83", "1.76", "4.46", "2.14", "73.9", "52.0", "56.5", "-3.41", "1.79"],
         ["1D up", "30", "32.6", "0.23", "1.47", "2.70", "3.51", "1.43", "80.0", "60.9", "63.3", "-1.99", "2.10"],
         ["1D down", "45", "32.8", "-0.32", "-0.01", "0.54", "0.97", "0.46", "57.8", "49.2", "48.9", "-5.16", "0.86"],
         ["5D up", "19", "33.0", "0.10", "0.69", "2.12", "3.93", "1.47", "73.7", "58.7", "68.4", "-4.64", "2.36"],
         ["5D down", "56", "32.6", "-0.17", "0.55", "1.16", "1.32", "0.82", "64.3", "52.3", "50.0", "-4.31", "1.01"],
         ["Under 65", "401", "40.3", "-0.01", "0.08", "0.20", "0.41", "0.07", "51.1", "46.5", "39.4", "-4.89", "0.22"],
         ["65+", "83", "71.9", "0.19", "0.48", "0.55", "1.54", "0.60", "60.2", "47.7", "48.2", "-3.20", "0.54"],
         ["Under 45", "226", "30.3", "-0.00", "0.23", "0.27", "0.61", "-0.35", "47.8", "47.5", "43.4", "-5.37", "0.29"],
         ["60+", "111", "69.5", "0.18", "0.40", "0.40", "1.43", "0.55", "58.6", "46.8", "44.1", "-3.23", "0.35"],
         ["0–&lt;25", "67", "17.9", "0.04", "0.70", "0.93", "3.54", "0.01", "50.7", "51.2", "47.8", "-5.33", "1.12"],
         ["25–&lt;45", "159", "35.5", "-0.02", "0.03", "-0.00", "-0.64", "-0.49", "46.5", "45.9", "41.5", "-5.40", "-0.06"],
         ["45–&lt;60", "147", "51.6", "-0.04", "-0.16", "0.13", "-0.05", "0.21", "55.8", "45.6", "34.7", "-2.74", "0.18"],
         ["60–&lt;80", "108", "69.2", "0.18", "0.42", "0.39", "1.42", "0.50", "58.3", "46.7", "43.5", "-3.29", "0.35"],
         ["80–100", "3", "81.1", "-0.04", "-0.48", "0.47", "2.00", "1.99", "66.7", "48.7", "66.7", "-2.18", "0.56"]
       ];
       const gems=[
         ["Base", "69.16", "-26.20", "42.7", "7", "89.6", "185", "0", "0", "0", "6"],
         ["A45", "54.86", "-27.85", "44.9", "7", "78.9", "147", "53", "69", "87", "3"],
         ["B50", "29.96", "-30.71", "37.3", "8", "71.9", "153", "60", "77", "108", "11"],
         ["C55", "45.90", "-39.36", "37.4", "6", "67.2", "131", "66", "93", "107", "7"],
         ["D60", "35.80", "-32.23", "41.4", "6", "60.5", "116", "68", "93", "93", "4"],
         ["E65", "49.87", "-25.37", "50.0", "6", "55.5", "98", "73", "98", "85", "3"],
         ["Fup", "53.46", "-22.37", "42.7", "6", "88.2", "171", "50", "65", "103", "3"],
         ["Grec", "54.35", "-28.14", "46.1", "6", "80.1", "152", "55", "81", "104", "3"],
         ["Base", "113.41", "-25.96", "48.6", "7", "91.8", "109", "0", "0", "0", "2"],
         ["A45", "88.63", "-27.85", "47.4", "7", "83.9", "95", "31", "27", "47", "2"],
         ["B50", "40.88", "-28.35", "40.8", "8", "78.5", "103", "37", "33", "67", "5"],
         ["C55", "76.43", "-30.85", "43.4", "6", "74.3", "83", "41", "45", "63", "2"],
         ["D60", "49.81", "-31.68", "43.0", "6", "68.4", "79", "44", "44", "61", "2"],
         ["E65", "71.66", "-20.28", "52.2", "6", "64.3", "67", "48", "50", "57", "1"],
         ["Fup", "69.76", "-22.37", "45.5", "5", "88.7", "112", "31", "29", "65", "1"],
         ["Grec", "83.89", "-28.14", "53.3", "3", "82.7", "90", "35", "40", "58", "0"],
         ["Base", "3.66", "-24.70", "32.9", "8", "85.1", "76", "0", "0", "0", "4"],
         ["A45", "2.95", "-18.68", "36.0", "5", "67.7", "50", "21", "43", "41", "1"],
         ["B50", "7.97", "-21.44", "29.8", "7", "60.2", "47", "22", "45", "41", "4"],
         ["C55", "2.27", "-20.30", "26.7", "6", "51.7", "45", "24", "49", "44", "4"],
         ["D60", "14.07", "-15.88", "38.2", "5", "43.2", "34", "23", "50", "32", "1"],
         ["E65", "14.44", "-11.54", "46.7", "5", "39.4", "30", "24", "49", "28", "1"],
         ["Fup", "20.39", "-18.70", "35.0", "6", "86.6", "60", "18", "33", "37", "3"],
         ["Grec", "4.39", "-17.77", "33.3", "6", "74.5", "63", "19", "38", "45", "4"],
         ["2020", "1.20", "1.20", "1.20", "1.20", "1.20", "1.20", "1.20", "1.20"],
         ["2021", "255.91", "251.04", "71.28", "106.91", "111.02", "173.41", "133.85", "167.98"],
         ["2022", "92.91", "16.21", "-3.65", "3.78", "-12.15", "-3.69", "38.27", "-1.43"],
         ["2023", "134.16", "95.71", "74.71", "65.78", "76.36", "125.64", "100.18", "151.63"],
         ["2024", "26.30", "51.11", "31.99", "165.60", "52.03", "42.64", "25.86", "68.63"],
         ["2025", "-7.74", "-7.56", "0.12", "-16.95", "-12.02", "-1.73", "19.37", "3.67"],
         ["2026", "23.36", "22.01", "24.81", "21.20", "41.58", "34.22", "32.49", "14.77"]
       ];
       const table=(header,rows)=>`<div class="brScroll" tabindex="0" aria-label="Scroll across for all columns"><table><thead><tr>${header.split('|').map(h=>'<th scope="col">'+h+'</th>').join('')}</tr></thead><tbody>${rows.map(row=>'<tr><th scope="row">'+row[0]+'</th>'+row.slice(1).map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;
       const basket=(first,start,end)=>table(first+'|Dates|10D %|Basket up %|5D %|20D %|1D %|Median %|Stocks up %|Majority %|P10 %|Lag 10D %|Avg. score',market.slice(start,end).map(row=>[0,1,5,8,4,6,3,7,9,10,11,12,2].map(i=>row[i])));
       const sim=i=>table('Rule|CAGR %|Drawdown %|Win %|Loss streak|Invested %|Closed|Missed wins|Skipped losses|Other|Size cuts',gems.slice(i,i+8));
       modal.innerHTML=`<div class="brHead"><div><small>TRINITY  ·  RESEARCH</small><div id="brTitle">Market breadth</div></div><button type="button" autofocus>Close</button></div>
       <div class="brBody">
       <b>23 Dec 2020 – 22 Dec 2026</b> · 1,482 sessions
       <p>The equal-weight basket gained <strong>1.13% on average</strong> over the next 10 sessions. It rose on 64.1% of dates. On average, only 51.3% of individual stocks rose, so a few large winners could lift the basket.</p>
       <p>Scores of 70 to under 80 preceded gains on 74.7% of dates. Very low readings sometimes preceded rebounds too. No single score reliably separated good markets from bad ones in the later test.</p>
       <div class="brNote">Swipe each table sideways for more columns. D means trading sessions. Ranges include the lower limit and exclude the upper limit, except 100.</div>
       <h4>01 · Returns by breadth score</h4>
       ${basket('Score',0,14)}
       <p>The Dates column counts valid 10D windows. Each horizon shows the average return from that close using available dates. Lag 10D starts one close later. Median and P10 show the midpoint and bottom tenth cutoff of 10D returns.</p>
       <p>Basket up counts positive windows. Stocks up measures the average share of stocks gaining. Majority counts dates when over half gained.</p>
       <h4>02 · Rising or falling?</h4>
       <p>At 30 to under 35, the basket gained on 24 of 30 rising days versus 26 of 45 falling days over the next 10 sessions. The samples are small.</p>
       ${basket('30–&lt;35',31,35)}
       <p>These groups compare the score with five sessions earlier. Flat readings are excluded.</p>${basket('Score · 5D',21,31)}
       <h4>03 · By signal year</h4><p>Each row averages forward returns for that year’s dates. The first and last years are partial.</p>${basket('Year',14,21)}
       <h4>04 · Did the cutoffs hold up?</h4>
       <p>Both return and downside tests selected 65 using 977 dates through 22 Dec 2024. The development gaps were +0.61 and +1.29 percentage points respectively. On 484 later dates the 10D advantage narrowed to 0.35 points.</p>
       ${basket('Later scores',35,39)}${basket('App ranges',39,44)}
       <p>95% intervals from resampling 20-session blocks all include zero. The advantage could have gone either way.</p>
       ${table('Comparison|Gap in points|95% interval',[['≥65 vs &lt;65 · 10D','+0.35','−1.25 to +1.81'],['Same · P10','+1.22','−9.03 to +10.21'],['≥60 vs &lt;45 · 10D','+0.12','−1.98 to +1.86'],['Same · P10','−0.67','−12.36 to +8.90']])}
       <h4>05 · Three Gems V2</h4>
       <p>We separately simulated entry filters. The original strategy had the highest six-year annualized return. Requiring rising breadth reduced the worst decline by 3.83 percentage points but reduced annualized return by 15.70 points.</p>
       <p>Base allows all dates. A45 through E65 require at least the stated score. Fup requires a daily rise. Grec requires 65 or higher, or a rise from below 35.</p>
       <b>Full six years · 1,482 sessions</b>${sim(0)}
       <b>23 Dec 2020 – 20 Dec 2024 · 987 sessions</b>${sim(8)}
       <b>23 Dec 2024 – 22 Dec 2026 · 495 sessions</b>${sim(16)}
       <p>Each period starts in cash. CAGR measures annualized growth. Drawdown measures the largest peak-to-trough fall. Loss streak counts consecutive losing trades. Invested shows average exposure. Closed counts completed trades.</p>
       <p>Missed wins and skipped losses count baseline trades absent on the same stock and fill date. Other counts extra entries. Size cuts count position reductions.</p>
       <b>Annual returns (%) · continuous portfolio</b>
       ${table('Year|Base|A45|B50|C55|D60|E65|Fup|Grec',gems.slice(24).concat([['Open days',1482,1062,920,796,690,580,788,726]]))}
       <p>2020 and 2026 are partial. Open days count dates each rule allowed entries over six years.</p>
       <h4>06 · Method and limits</h4>
       <p>Trinity averages the percentages above the 10, 20, 50 and 200-session exponential moving averages. Mean score 56.02, median 57.60. The middle 80% ranged from 29.09 to 79.15.</p>
       <p>We replayed the 885-stock list from 21 Dec 2026. Daily counts ranged from 556 to 816 with a median of 651. All 1,482 scores matched. Only nine dated membership snapshots were available. Using later membership and sector assignments can bias earlier results.</p>
       <p>Basket returns exclude costs. We required 95% price coverage, leaving 1,471 of 1,472 possible 10D windows. Median coverage was 100%. On 61 dates at least one stock moved over 100% in absolute terms. Overlapping dates share returns.</p>
       <p>Three Gems used next-close fills, 0.50% round-trip costs and 6% annual interest on idle cash. Taxes and extra slippage were excluded. There were 1,324 candidate days and 1,225 sessions with prior macro inputs. All 24 simulations matched the V2 replay. Rankings matched six of seven archived sessions. The later period had already been explored.</p>
       <div class="brNote">These historical simulations describe past outcomes. They do not predict returns or change Trinity’s live rules.</div></div>`;
       modal.querySelector('button').onclick=()=>modal.close();
     }
     modal.showModal();
     modal.querySelector('.brBody').scrollTop=0;
   };
 }
 function makeGuide(card,history){
   const guide=document.createElement('div');
   guide.className='bgGuide';
   guide.innerHTML=`<div class="bgRead"></div>
    <details><summary>Compare all 13 breadth ranges</summary>
    <div class="bgLine bgHint"><span>Score</span><span>Dates</span><span>Avg. return</span><span>Basket up</span></div>
    ${bands.map(([_,n,r,w],i)=>`<div class="bgLine bgBand"><span>${rangeName(i)}</span><span>${n}</span><span style="color:${colour(r)}">${ret(r)}</span><span>${w.toFixed(1)}%</span></div>`).join('')}
    <div class="bgLine"><b>All</b><b>1,471</b><b>+1.13%</b><b>64.1%</b></div>
    <div class="bgHint">Returns cover the following 10 sessions. 30–&lt;35 includes 30 and excludes 35. Ranges use the unrounded score.</div></details>
    <details><summary>How to read this study</summary>
    <p>Each day, Trinity counts the share of eligible stocks above each exponential moving average (EMA) over 10, 20, 50 and 200 sessions. The score averages these four percentages. The arrow shows the change in points since the previous close.</p>
    <p>From 23 Dec 2020 to 22 Dec 2026, breadth averaged 56.02 across 1,482 closes. Half the scores were below 57.60. The middle 80% fell between 29.09 and 79.15.</p>
    <p>For 1,471 dates with sufficient data, we measured the equal-weight stock basket’s return from the signal close to the close 10 sessions later, before costs. “Basket up” counts how often the basket gained. “Stocks up” averages the fraction of individual stocks that gained.</p>
    <p>This fixed historical study uses the December 2026 stock list. Past membership differed, which can bias returns. Dates overlap. The later two years did not establish 65 as a reliable cutoff.</p>
    <p>Three Gems is a separate strategy. None of the seven entry filters beat its original six-year simulated CAGR of 69.16%. The daily-rise filter reduced maximum drawdown from 26.20% to 22.37% while CAGR fell to 53.46%.</p></details>`;
   addStudy(guide);
   card.append(guide);
   const read=guide.querySelector('.bgRead'),rows=guide.querySelectorAll('.bgBand');
   let selected;
   return p=>{
     if(selected===p.d)return;
     selected=p.d;
     const i=bands.findIndex(([hi])=>p.v<hi||hi===100);
     const [,n,r,w,up,title,copy]=bands[i];
     const before=history[history.indexOf(p)-1],diff=before?p.v-before.v:null;
     const direction=diff===null?'':diff>0?'Rising':diff<0?'Falling':'Flat';
     const gap=p.v-56.02;
     rows.forEach((el,j)=>el.classList.toggle('bgCurrent',i===j));
     const display=Number(p.v.toFixed(1))===bands[i][0]&&i!==12?'&lt;'+bands[i][0]:p.v.toFixed(1);
     const directionRows=i===3?`<div class="bgDirection"><div class="bgHint">Within this range · average 10-session return</div>
       ${[['Rising',30,'+2.70%'],['Falling',45,'+0.54%']].map(([d,count,avg])=>`<div class="btRow ${direction===d?'bgCurrent':''}"><span>${d===direction?'● ':''}${d} · ${count} dates</span><b>${avg}</b></div>`).join('')}</div>`:'';
     read.innerHTML=`<div class="btRow bgCap"><span>READING THE SCORE</span><span>${day(p.d)} · ${display}</span></div>
       <div class="bgTitle">${title}${direction?` <span style="color:${colour(diff)}">· ${direction}</span>`:''}</div>
       <div class="bgHint">Higher scores mean more stocks are above their moving averages. The arrow shows the daily change in points.</div>
       <div class="bgScale" aria-hidden="true"><i style="left:${p.v}%"></i></div>
       <div class="btRow bgHint"><span>0</span><b>6-year average · 56.02</b><span>100</span></div>
       <div class="bgGap">${Math.abs(gap)<.05?'Near the six-year average':Math.abs(gap).toFixed(1)+' points '+(gap<0?'below':'above')+' average'}</div>
       <div class="btRow"><b>Score ${rangeName(i)}</b><span class="bgHint">${n} historical dates</span></div>
       <div class="bgHint">What followed over the next 10 trading sessions</div>
       <div class="bgStats"><div>Avg. return<b style="color:${colour(r)}">${ret(r)}</b></div><div>Basket up<b>${w.toFixed(1)}%</b></div><div>Stocks up<b>${up.toFixed(1)}%</b></div></div>
       <div>${copy}</div>${directionRows}
       <div class="bgHint bgCaution">2020–26 stock basket · Past results only. This is neither a forecast nor a Three Gems entry signal.</div>`;
   };
 }
 function mount(){
   const bar=document.getElementById('breadthBar');
   if(!bar)return;
   const style=document.createElement('style');
   style.textContent=`
#tmBreadthTrend .brOpen,#tmBreadthTrend .brHead button{display:flex;align-items:center;justify-content:center;gap:7px;background:#164739;color:#fff;cursor:pointer;min-height:38px;padding:8px 14px;border-radius:22px}
#tmBreadthTrend .brOpen{margin:12px auto 0}
#tmBreadthTrend .brPaper{margin:auto;padding:0;border:0;border-radius:21px;width:min(730px,94vw);max-width:94vw;max-height:88dvh;overflow:hidden;color:#1c4439;background:#fbfdfb;box-shadow:0 18px 65px #092d2755;text-align:left;font:13px/1.55 system-ui;white-space:normal}
#tmBreadthTrend .brPaper[open]{display:flex;flex-direction:column}
#tmBreadthTrend .brPaper::backdrop{background:#0a241fc2}
#tmBreadthTrend .brHead{display:flex;align-items:center;justify-content:space-between;padding:14px 17px;background:#e6f2eb;font-weight:750}
#tmBreadthTrend .brHead small{letter-spacing:1.4px;font-size:10px}
#brTitle{font-size:19px}
#tmBreadthTrend .brBody{padding:17px;overflow-y:auto;overscroll-behavior:contain}
#tmBreadthTrend .brBody p{font:inherit;color:#35594f;margin:10px 0 14px}
#tmBreadthTrend .brNote{border-left:3px solid #b79150;background:#faf5e7;padding:10px 12px;font-size:12px}
#tmBreadthTrend .brBody h4{font:750 16px system-ui;color:#134839;margin:23px 0 12px}
#tmBreadthTrend .brScroll{overflow:auto;border-radius:12px;border:1px solid #dce9e2;margin:10px 0 16px}
#tmBreadthTrend .brScroll table{width:100%;table-layout:auto;border-collapse:separate;border-spacing:0;min-width:0;font:12px system-ui;font-variant-numeric:tabular-nums}
#tmBreadthTrend .brScroll :is(td,th){position:static;text-align:right;white-space:nowrap;background:#fff;color:#21493f;padding:9px;border:0;width:auto}
#tmBreadthTrend .brScroll tr:nth-child(even)>*{background:#f2f7f4}
#tmBreadthTrend .brScroll tr>th:first-child{position:sticky;left:0;z-index:1;text-align:left;border-right:1px solid #dce9e2}
#tmBreadthTrend .brScroll thead th{background:#dceee6}

   #tmBreadthTrend .bgGuide{margin:16px auto 0;max-width:620px;border-top:1px solid #d8e8df;padding-top:15px;font-size:13px;line-height:1.5;color:#234b41}
   #tmBreadthTrend .bgCap{font-weight:750;font-size:10px;letter-spacing:.8px;color:#537569}
   #tmBreadthTrend .bgTitle{font-size:clamp(15px,4.3vw,19px);font-weight:750;letter-spacing:-.35px;margin:5px 0}
   #tmBreadthTrend .bgHint{color:#546e66;font-size:11.5px;line-height:1.45}
   #tmBreadthTrend .bgScale{position:relative;margin:17px 6px 7px;height:7px;background:linear-gradient(90deg,#c1786c,#dfba75 42%,#8cc1a0 63%,#08765b);border-radius:6px}
   #tmBreadthTrend .bgScale:after{content:"";position:absolute;left:56.02%;height:13px;top:-3px;border-left:2px solid #635031}
   #tmBreadthTrend .bgScale i{position:absolute;top:50%;transform:translate(-50%,-50%);width:11px;height:11px;border-radius:100%;background:#113e34;border:2px solid white;box-shadow:0 0 0 1px #164737;z-index:1}
   #tmBreadthTrend .bgGap{font-weight:650;text-align:center;font-size:12px;margin:2px 0 14px}
   #tmBreadthTrend .bgStats{display:grid;grid-template-columns:repeat(3,1fr);background:#eff6f2;border-radius:13px;text-align:center;margin:10px 0;padding:11px 0;font-size:11px}
   #tmBreadthTrend .bgStats div+div{border-left:1px solid #d1e3da}
   #tmBreadthTrend .bgStats b{display:block;font-size:clamp(14px,4.1vw,18px);letter-spacing:-.4px}
   #tmBreadthTrend .bgDirection{margin-top:10px}
   #tmBreadthTrend .bgDirection .btRow{padding:5px 8px;border-radius:8px;font-size:12px;margin-top:3px}
   #tmBreadthTrend .bgCaution{padding:10px 0 12px}
   #tmBreadthTrend details{padding:0;border:0;border-top:1px solid #dfebe4;background:none;text-align:left}
   #tmBreadthTrend summary{cursor:pointer;font:650 12px/1.4 system-ui;color:#175b48;padding:13px 0}
   #tmBreadthTrend .bgLine{display:grid;grid-template-columns:1.2fr .78fr 1.15fr 1fr;font-size:11px;padding:6px 3px;gap:2px;text-align:right;border-radius:6px}
   #tmBreadthTrend .bgLine>:first-child{text-align:left}
   #tmBreadthTrend .bgCurrent{background:#fcf2dd;color:#6c4d13;font-weight:700}
   #tmBreadthTrend details p{font:400 12px/1.55 system-ui;color:#435f57;margin:0 0 12px}


   #tmHomeBreadth [data-when]::after{content:attr(data-when);display:block;font:550 10px system-ui;color:#506e65}
   #tmBreadthTrend .bsPanel{margin:16px auto 0;max-width:620px;border-top:1px solid #cfe2da;padding-top:15px}
   #tmBreadthTrend .bsCells{display:grid;grid-template-columns:repeat(3,1fr);gap:3px;background:#edf5f0;border-radius:13px;padding:4px;margin:5px 0 8px}
   #tmBreadthTrend .bsCells>div{text-align:center;padding:7px 0;font-size:11px}
   #tmBreadthTrend .bsCells b{display:block;font-size:16px}
   #tmBreadthTrend .bsLatest{background:#18483b;color:white;border-radius:10px}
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
     const key=JSON.stringify(current());
     if(old&&old.dataset.end===end&&old.dataset.snapshot===key)return;
     if(old?.querySelector('dialog[open]'))return;
     old?.remove();
     const history=series(end,20);
     if(end===latest())for(const p of readings){
       if(p.slot==='close'&&p.day>end)history.push({d:p.day,v:p.score});
     }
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
     const showGuide=makeGuide(card,history);
     showGuide(last);
     function draw(){
       const data=history.slice(-span),n=data.length;
       card.querySelectorAll('.btTabs button').forEach(b=>b.setAttribute('aria-pressed',Number(b.dataset.span)===span));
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
         showGuide(p);
         const label=day(p.d)+' · '+p.v.toFixed(1);
         plot.setAttribute('aria-valuenow',idx+1);plot.setAttribute('aria-valuetext',label);
         foot.innerHTML=`<b style="color:#184c41">${label}</b><span>${n} sessions · Low ${Math.min(...vals).toFixed(1)} · High ${Math.max(...vals).toFixed(1)}</span>`;
       }
       inspect(n-1);
       plot.onpointerdown=plot.onpointermove=e=>{if(e.type==='pointermove'&&!e.buttons&&e.pointerType!=='mouse')return;const box=plot.getBoundingClientRect();inspect(Math.round(((e.clientX-box.left)*326/box.width-30)/272*(n-1)))};
       plot.onkeydown=e=>{if(['ArrowRight','ArrowLeft'].includes(e.key)){e.preventDefault();inspect(idx+(e.key==='ArrowLeft'?-1:1))}};
     }
     card.querySelectorAll('.btTabs button').forEach(b=>b.onclick=()=>{span=Number(b.dataset.span);draw()});
     draw();card.dataset.snapshot=key;snapshotCard(card);bar.prepend(card);
   }
   new MutationObserver(sync).observe(document.body,{attributes:true,attributeFilter:['data-tm-page']});
   new MutationObserver(sync).observe(bar,{childList:true});sync();
   if(location.protocol==='https:'&&document.querySelector('meta[name="trinity-account"]')){
     const refresh=async()=>{await refreshReadings();sync();updateHome()};
     const connect=()=>{
       const a=document.getElementById('tmHomeBreadth');
       if(a&&!a.dataset.bsBound){
         a.dataset.bsBound='1';
         new MutationObserver(updateHome).observe(a,{childList:true,subtree:true,characterData:true});
       }
       updateHome();
     };
     new MutationObserver(connect).observe(bar,{childList:true});
     new MutationObserver(()=>{connect();refresh()}).observe(document.body,{attributes:true,attributeFilter:['data-tm-page']});
     document.addEventListener('visibilitychange',refresh);
     bar.addEventListener('close',()=>setTimeout(sync,0),true);
     setInterval(()=>{connect();refresh()},30000);
     connect();refresh();
   }
 }
 if(typeof document!=='undefined'&&typeof MutationObserver!=='undefined'){
   if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount,{once:true});else mount();
 }
 return {series,change};
})();
