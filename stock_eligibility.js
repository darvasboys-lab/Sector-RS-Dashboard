/* Shared eligibility gate. Unknown stocks are never recommended. */
const stockEligibility = (() => {
  function reason(symbol, raw=window.ELIGIBILITY_DATA){
    if(!raw||raw.version!==1||raw.sessions?.length!==20)return 'Eligibility data not ready';
    const item=Object.hasOwn(raw.items,symbol)?raw.items[symbol]:null;
    if(!item||!Number.isFinite(item[0]))return 'Market cap unavailable';
    if(item[0]<3000)return 'Market cap below ₹3,000 Cr';
    if(!Number.isInteger(item[1])||item[1]<0)return 'Circuit history unavailable';
    if(item[1]>=3)return 'Frequent price-band hits';
    return '';
  }
  const allowed=s=>reason(s)==='';
  function description(){
    const raw=window.ELIGIBILITY_DATA;
    if(!raw||raw.version!==1||raw.sessions?.length!==20)return 'Eligibility pending · run stock_eligibility.py · stock results hidden until ready';
    const keys=Object.keys(raw.items),ok=keys.filter(allowed).length;
    return 'Eligibility: '+ok+'/'+keys.length+' stocks · ₹3,000 Cr+ · max 2 band-hit sessions / 20 · NSE '+raw.asof+' · current screen applied to replay';
  }
  function mount(){
    const bar=document.querySelector('.top-bar');if(!bar)return;
    const box=document.createElement('details');box.id='eligibilityBox';box.className='card';box.style.marginBottom='14px';
    const summary=document.createElement('summary');summary.style.cursor='pointer';summary.textContent=description();box.append(summary);
    const note=document.createElement('div');note.className='sub';note.style.margin='8px 0';note.textContent='All stock recommendations and exports use this filter. Market breadth uses only eligible stocks; sector benchmark indices and original RS ranks retain the full historical universe. Latest downloaded eligibility is used even on historical dates; not a point-in-time backtest. Band hits count distinct sessions, not necessarily all-day circuit locks.';box.append(note);
    const raw=window.ELIGIBILITY_DATA;
    if(raw?.items){
      const counts={};Object.keys(raw.items).forEach(s=>{const r=reason(s);if(r)counts[r]=(counts[r]||0)+1;});
      const stats=document.createElement('div');stats.className='sub';stats.textContent=Object.entries(counts).map(([k,v])=>k+': '+v).join(' · ');box.append(stats);
      const input=document.createElement('input');input.placeholder='Check excluded symbol';input.style.cssText='background:#21262d;color:#e6edf3;border:1px solid #30363d;padding:8px;border-radius:6px';box.append(input);
      const result=document.createElement('span');result.style.marginLeft='8px';box.append(result);
      input.oninput=()=>{const s=input.value.trim().toUpperCase().replace(/^NSE:/,'').replace(/\.NS$/,'');const v=Object.hasOwn(raw.items,s)?raw.items[s]:null;result.textContent=s?(reason(s)||'Eligible')+(v&&Number.isFinite(v[0])?' · ₹'+v[0].toLocaleString('en-IN',{maximumFractionDigits:1})+' Cr · '+v[1]+'/20 band-hit sessions':''):'';};
    }
    document.getElementById('breadthBar').before(box);
  }
  document.addEventListener('DOMContentLoaded',mount);
  return {allowed,reason,description};
})();
