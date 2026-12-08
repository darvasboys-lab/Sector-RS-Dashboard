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
      ['trCopy','trBody',1],['msCopy','msBody',1],[null,'msPlanBody',1]];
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
  document.addEventListener('DOMContentLoaded',mount);
  return {pick};
})();
