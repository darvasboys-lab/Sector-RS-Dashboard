/* Read-only display of immutable local recommendation records. */
const recommendationJournal=(()=>{
  const num=v=>Number.isFinite(v)?v.toFixed(2):'—';
  const money=v=>Number.isFinite(v)?'₹'+v.toFixed(2):'—';
  const pct=v=>Number.isFinite(v)?(v>0?'+':'')+v.toFixed(2)+'%':'—';
  const sources=['Early Catch-Up','Smart Shortlist','Rotation','Master Entry Plans','Sector divergence','20 EMA Smart'];
  function selected(books,date,source,state){
    return books.filter(b=>(!date||date===b.date)&&(!source||source===b.source))
      .flatMap(b=>b.rows.filter(r=>!state||r.state===state).map(r=>({...r,date:b.date,source:b.source,recordedAt:b.recordedAt,context:b.context})));
  }
  function summary(rows){
    const observed=rows.filter(r=>Number.isFinite(r.performance?.return));
    const closed=rows.filter(r=>r.performance?.modelExit&&Number.isFinite(r.performance.modelReturn));
    const avg=(a,k)=>a.length?a.reduce((s,r)=>s+r.performance[k],0)/a.length:null;
    return {count:rows.length,observed:observed.length,average:avg(observed,'return'),positive:observed.filter(r=>r.performance.return>0).length,closed:closed.length,modelAvg:avg(closed,'modelReturn'),modelWins:closed.filter(r=>r.performance.modelReturn>0).length};
  }
  function mount(){
    const el=id=>document.getElementById(id),bar=el('actionBar'),hint=el('hint');
    if(!bar||!hint)return;
    const panel=document.createElement('section');
    panel.id='recommendationJournalPanel';panel.className='card';panel.hidden=true;panel.style.marginBottom='14px';
    panel.innerHTML='<div class="mini-hdr"><h3>Recommendation Journal · since 08 Dec 2026</h3><button id="rjExport" class="primary" style="margin-left:auto">Export CSV</button><button id="rjClose">Collapse</button></div>'+
      '<div class="mini-hdr"><label>Signal date <select id="rjDate"></select></label><label>Source <select id="rjSource"></select></label><label>Status <select id="rjState"><option value="">All</option><option>Sector Idea</option><option>Qualified</option><option>Trigger</option><option>Watch</option><option>Early Plan</option><option>Emerging</option><option>Independent</option><option>Screen</option></select></label><label>Rotation version <select id="rjVersion"><option value="">All versions</option><option value="9" selected>Balanced rotation (V27.3)</option><option value="8">Confirmed-sector (V27.2)</option><option value="7">Legacy V27</option></select></label><label><input id="rjFull" type="checkbox"> Full performance</label></div>'+
      '<div id="rjSummary" style="display:flex;gap:10px;flex-wrap:wrap;margin:8px 0"></div><div class="sub" id="rjInfo"></div><div style="max-height:560px;overflow:auto;margin:8px 0"><table id="rjTable"><thead><tr>'+
      ['Date / source','Stock / setup','Signal ₹','Latest ₹','Since signal','5D','10D','Peak close gain','Model status','Model return'].map(h=>'<th>'+h+'</th>').join('')+
      ['1D','3D','20D','Worst close return','First EMA20 exit','Modeled entry / exit'].map(h=>'<th class="rj-extra">'+h+'</th>').join('')+
      '<th>Details</th></tr></thead><tbody id="rjBody"></tbody></table></div>'+
      '<details><summary>Daily archive coverage and calculation rules</summary><div id="rjCoverage" class="sub"></div><p class="sub">Early Catch-Up is the default journal source: up to five chart research ideas, frozen reasons and verified refresh coverage. Discovery v2 rejects laggards and frequent EMA20 breakdowns; v1 records are preserved for comparison. No modeled trade returns for chart-research ideas; only signal-price performance. Smart Shortlist retains the previous strict selection. Earlier records without freshness provenance remain visible as unverified legacy records. First saved list per source and date (rotation version separately); new rotation separately stores qualified, awaiting entry, emerging-sector observations, conditional early plans and independent leaders. Early plans have hypothetical next-close trade outcomes, not confirmed rotation. Legacy archives are retained; new-version view excludes legacy rotation by default. original JSON files in recommendation_journal/ never overwritten. Zero matches are recorded, unavailable sources are not fabricated. No replay backfill. Late captures retain actual recording timestamp. Signal returns use adjusted daily closes, not actual broker P&amp;L. Peak/worst include zero baseline; no intraday highs/lows. 1/3/5/10/20D count subsequent cached market sessions. Revised price history is flagged. Model: Smart Shortlist / Rotation / Master only, next-session close entry; pending trigger must be met; risk 0.5–3% / 0.5–5%, remaining R/R ≥2 / ≥1.5; exit on close below EMA20 or structural stop/target, or after 10 / 20 held sessions. No costs or portfolio sizing. Hypothetical close-reference results, not actual trades. Repeated stocks across lists/dates are distinct signals. Averages are signal-level, not portfolio returns.</p></details>';
    bar.after(panel);
    const style=document.createElement('style');
    style.textContent='#rjTable{font-size:12px;font-variant-numeric:tabular-nums}#rjTable th{position:sticky;top:0;background:#161b22;white-space:nowrap;z-index:1}#rjTable td{padding:7px;vertical-align:middle}#rjTable:not(.rj-full) .rj-extra{display:none}#rjTable .rj-pos{color:#7ee787}#rjTable .rj-neg{color:#f85149}#rjSummary>div{border:1px solid #30363d;border-radius:7px;padding:8px 12px;min-width:100px}#rjSummary strong{display:block;font-size:20px}#rjDialog{width:min(760px,94vw);max-height:85vh;background:#161b22;color:#e6edf3;border:1px solid #30363d;border-radius:10px;padding:16px;overflow:auto}#rjDialog::backdrop{background:#000b}#rjDialog pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}';
    document.head.append(style);
    const toggle=document.createElement('button');toggle.className='primary';toggle.type='button';toggle.textContent='Journal ▸';hint.before(toggle);
    const raw=window.RECOMMENDATION_JOURNAL,books=raw?.version===1?raw.books||[]:[];
    const dates=[...new Set(books.map(b=>b.date))].sort().reverse();
    el('rjDate').append(new Option('All dates',''),...dates.map(d=>new Option(d,d)));
    el('rjSource').append(new Option('All sources',''),...sources.map(s=>new Option(s,s)));
    if(dates.length)el('rjDate').value=dates[0];
    el('rjSource').value='Early Catch-Up';
    let visible=[];
    function make(tag,value,cls){
      const node=document.createElement(tag);node.textContent=value;if(cls)node.className=cls;return node;
    }
    function add(row,value,cls){const td=row.insertCell();td.textContent=value;if(cls)td.className=cls;return td;}
    function detail(r){
      let dialog=el('rjDialog');
      if(!dialog){dialog=document.createElement('dialog');dialog.id='rjDialog';document.body.append(dialog);}
      dialog.replaceChildren();
      const head=make('div','','mini-hdr'),title=make('h3',r.symbol+' · '+r.date),close=make('button','Close');
      close.style.marginLeft='auto';close.onclick=()=>dialog.close();head.append(title,close);
      const original={...r};delete original.performance;
      dialog.append(head,make('p','Original archived recommendation:'),make('pre',JSON.stringify(original,null,2)),make('p','Current price-cache performance:'),make('pre',JSON.stringify(r.performance,null,2)));
      dialog.showModal();
    }
    function render(){
      const version=el('rjVersion').value;visible=selected(books.filter(b=>b.source==='Early Catch-Up'?(!version||b.context?.discoveryVersion===2):b.source!=='Rotation'||!version||String(b.context?.scannerVersion)===version),el('rjDate').value,el('rjSource').value,el('rjState').value);
      visible.sort((a,b)=>b.date.localeCompare(a.date)||a.source.localeCompare(b.source)||a.rank-b.rank);
      const body=el('rjBody');body.replaceChildren();el('rjTable').classList.toggle('rj-full',el('rjFull').checked);
      const s=summary(visible),host=el('rjSummary');host.replaceChildren();
      const metrics=[['Ideas',String(s.count)],['Avg signal return',pct(s.average)],['Positive signals',s.observed?s.positive+'/'+s.observed:'—'],['Closed model avg',pct(s.modelAvg)],['Model wins',s.closed?s.modelWins+'/'+s.closed:'—']];
      for(const [label,value] of metrics){
        const box=document.createElement('div');box.append(make('div',label,'sub'),make('strong',value));host.append(box);
      }
      el('rjInfo').textContent=raw?.version===1?'Price cache through '+raw.latest+' · Last update '+raw.updatedAt+' · Not actual P&L.':'Run recommendation_journal.py to initialize the archive.';
      const coverage=el('rjCoverage');coverage.replaceChildren();
      for(const [key,val] of Object.entries(raw?.statuses||{}))coverage.append(make('div',key+' · '+val));
      for(const d of dates){
        if(el('rjDate').value&&el('rjDate').value!==d)continue;
        const counts=books.filter(b=>b.date===d).map(b=>b.source+(b.source==='Rotation'?' v'+b.context?.scannerVersion:'')+': '+b.rows.length);
        coverage.append(make('div',d+' · '+counts.join(' | ')));
      }
      for(const r of visible){
        const p=r.performance||{},tr=body.insertRow(),a=add(tr,r.date);
        a.append(make('div',r.source+(r.source==='Rotation'?' · '+({9:'V27.3',8:'V27.2',7:'Legacy V27'}[r.context?.scannerVersion]||'Other version'):''),'sub'));if(!r.context?.dataFreshness?.verified)a.append(make('div','Legacy · freshness unverified','sub'));
        const stock=add(tr,'');stock.append(make('strong',r.symbol),make('div',r.setup,'sub'),make('div',r.state+' · RS '+num(r.rs),'sub'));
        add(tr,money(r.signalPrice));
        const latest=add(tr,money(p.latest));if(p.latestDate)latest.append(make('div',p.latestDate,'sub'));
        const ret=(v,extra=false)=>add(tr,pct(v),(extra?'rj-extra ':'')+(v>0?'rj-pos':v<0?'rj-neg':''));
        ret(p.return);ret(p.horizons?.['5']);ret(p.horizons?.['10']);ret(p.peak);
        add(tr,p.modelStatus||'—');ret(p.modelReturn);
        ret(p.horizons?.['1'],true);ret(p.horizons?.['3'],true);ret(p.horizons?.['20'],true);ret(p.worst,true);
        add(tr,p.emaExit?p.emaExit.date+' · '+pct(p.emaExit.return):'—','rj-extra');
        const entry=p.modelEntry?p.modelEntry.date+' '+money(p.modelEntry.price):'—';
        const exit=p.modelExit?p.modelExit.date+' '+money(p.modelExit.price):'—';
        add(tr,entry+' → '+exit,'rj-extra');
        const btn=make('button','View');btn.type='button';btn.onclick=()=>detail(r);add(tr,'').append(btn);
      }
      if(!visible.length){const td=body.insertRow().insertCell();td.colSpan=el('rjFull').checked?17:11;td.textContent='No recorded ideas for these filters. See archive coverage for zero-match days or missing sources.';}
      el('rjExport').disabled=!visible.length;
    }
    function csv(rows){
      const fields=['Signal date','Source','Scanner version','Rank','Stock','Setup','State','RS','Signal close','Recorded at','Latest quote date','Latest close','Signal return %','1D %','3D %','5D %','10D %','20D %','Peak close %','Worst close %','EMA20 exit date','EMA20 exit return %','Model status','Model entry date','Model entry','Model exit date','Model exit','Model return %'];
      const safe=v=>'"'+String(v??'').replace(/"/g,'""')+'"';
      const data=rows.map(r=>{
        const p=r.performance||{};
        return [r.date,r.source,r.context?.scannerVersion,r.rank,r.symbol,r.setup,r.state,r.rs,r.signalPrice,r.recordedAt,p.latestDate,p.latest,p.return,...['1','3','5','10','20'].map(k=>p.horizons?.[k]),p.peak,p.worst,p.emaExit?.date,p.emaExit?.return,p.modelStatus,p.modelEntry?.date,p.modelEntry?.price,p.modelExit?.date,p.modelExit?.price,p.modelReturn];
      });
      return [fields,...data].map(row=>row.map(safe).join(',')).join('\r\n');
    }
    el('rjExport').onclick=()=>{
      const url=URL.createObjectURL(new Blob(['\ufeff',csv(visible)],{type:'text/csv;charset=utf-8'}));
      const a=document.createElement('a');a.href=url;a.download='recommendation-journal-'+(el('rjDate').value||'all')+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    };
    function open(v){panel.hidden=!v;toggle.textContent='Journal '+(v?'▾':'▸');if(v)render();}
    toggle.onclick=()=>open(panel.hidden);el('rjClose').onclick=()=>open(false);
    ['rjDate','rjSource','rjState','rjVersion','rjFull'].forEach(id=>el(id).onchange=render);render();
  }
  document.addEventListener('DOMContentLoaded',mount);
  return {selected,summary};
})();
