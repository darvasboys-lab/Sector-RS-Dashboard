/* Six calendar months of actual cached HLC (not invented OHLC candles). */
const priceChart=(()=>{
  window.SECTOR_PRICE_CHART_CACHE=Object.create(null);
  const pending=new Map(),decoded=new Map();
  const note=s=>'<div class="rsi-mini-note">'+s+'</div>';
  function index(){
    const m=window.PRICE_CHART_INDEX;
    return [1,2].includes(m?.version)&&Array.isArray(m.dates)&&m.fields?.join(',')===(m.version===2?'close,high,low,ema10,ema20,darvas_top,open':'close,high,low,ema10,ema20,darvas_top,darvas_bottom')&&/^g[0-9a-f]{32}$/.test(m.generation)?m:null;
  }
  function calendarStart(date){
    const t=new Date(date+'T00:00:00Z'),d=t.getUTCDate();
    t.setUTCDate(1);t.setUTCMonth(t.getUTCMonth()-6);
    const last=new Date(Date.UTC(t.getUTCFullYear(),t.getUTCMonth()+1,0)).getUTCDate();
    t.setUTCDate(Math.min(d,last));return t.toISOString().slice(0,10);
  }
  function lowerBound(dates,target){let a=0,b=dates.length;while(a<b){const m=(a+b)>>1;if(dates[m]<target)a=m+1;else b=m;}return a;}
  function load(symbol,m){
    const id=Object.hasOwn(m.symbols,symbol)?m.symbols[symbol]:null;
    if(!Number.isSafeInteger(id)||id<0)return Promise.reject(Error('No cached price chart for this stock.'));
    const key=m.generation+':'+id;
    if(decoded.has(key))return Promise.resolve(decoded.get(key));
    if(pending.has(key))return pending.get(key);
    const p=new Promise((resolve,reject)=>{
      const script=document.createElement('script');
      script.src='price_chart_cache/'+m.generation+'/'+id+'.js';
      script.onload=()=>{
        try{
          const packed=window.SECTOR_PRICE_CHART_CACHE[key];
          if(typeof packed!=='string')throw Error('Price chart payload missing.');
          const bytes=Uint8Array.from(atob(packed),c=>c.charCodeAt(0));
          if(bytes.length!==m.dates.length*28)throw Error('Price chart length mismatch.');
          const v=new DataView(bytes.buffer);decoded.set(key,v);
          delete window.SECTOR_PRICE_CHART_CACHE[key];
          if(decoded.size>24)decoded.delete(decoded.keys().next().value);
          resolve(v);
        }catch(e){reject(e);}finally{script.remove();}
      };
      script.onerror=()=>{script.remove();reject(Error('Local price chart unavailable. Run price_chart_data.py.'));};
      document.head.append(script);
    }).finally(()=>pending.delete(key));
    pending.set(key,p);return p;
  }
  function render(view,dates,date,size={},version=2){
    const end=lowerBound(dates,date);
    if(end>=dates.length||dates[end]!==date)return note('No price data for selected replay date.');
    const start=lowerBound(dates,calendarStart(date));
    const W=Math.max(240,Math.round(size.width||960)),H=Math.max(140,Math.round(size.height||620));
    const L=W<500?50:76,R=14,T=18,B=35;
    const read=(i,k)=>{if(i<0||i>=dates.length)return null;const v=view.getFloat32((i*7+k)*4,true);return Number.isFinite(v)&&v>0?v:null;};
    let lo=Infinity,hi=-Infinity,last=-1;
    for(let i=start;i<=end;i++){if(read(i,0)===null)continue;last=i;for(let k=0;k<(version===2?7:6);k++){const v=read(i,k);if(v!==null){lo=Math.min(lo,v);hi=Math.max(hi,v);}}}
    if(last<0)return note('No valid prices in six-month window.');
    const span=Math.max(hi-lo,hi*.01,.01);lo=Math.max(0,lo-span*.065);hi+=span*.065;
    const x=i=>L+(W-L-R)*(i-start)/Math.max(1,end-start);
    const y=v=>T+(H-T-B)*(hi-v)/(hi-lo);
    const f=v=>Number.isFinite(v)?v.toFixed(2):'—';
    let grid='',ranges='',levels='',candleCount=0,rangeCount=0;
    const nt=Math.max(3,Math.min(8,Math.floor((H-T-B)/55)));
    for(let j=0;j<=nt;j++){const v=lo+(hi-lo)*j/nt,py=y(v);grid+='<line x1="'+L+'" x2="'+(W-R)+'" y1="'+py+'" y2="'+py+'" stroke="#252d39"/><text x="'+(L-7)+'" y="'+(py+4)+'" text-anchor="end" fill="#aeb9c7" font-size="12">'+f(v)+'</text>';}
    const ticks=Math.max(2,Math.min(8,Math.floor((W-L-R)/105)));
    for(const i of new Set(Array.from({length:ticks},(_,j)=>Math.round(start+(end-start)*j/(ticks-1))))){
      grid+='<line x1="'+x(i)+'" x2="'+x(i)+'" y1="'+T+'" y2="'+(H-B)+'" stroke="#252d39"/><text x="'+x(i)+'" y="'+(H-10)+'" text-anchor="'+(i===start?'start':i===end?'end':'middle')+'" fill="#aeb9c7" font-size="12">'+dates[i].slice(5)+'</text>';
    }
    const bw=Math.max(1,Math.min(12,(W-L-R)/Math.max(1,end-start)*.65));
    let seg=null;
    function finish(){
      if(!seg)return;
      const a=Math.max(L,x(seg.a)-bw/2),b=Math.min(W-R,x(seg.z)+bw/2);
      levels+='<line class="darvas-top" x1="'+a+'" x2="'+Math.max(a+1,b)+'" y1="'+y(seg.t)+'" y2="'+y(seg.t)+'" stroke="#22c55e" stroke-width="1" />';
      seg=null;
    }
    for(let i=start;i<=end;i++){
      const c=read(i,0),h=read(i,1),l=read(i,2),t=read(i,5),o=version===2?read(i,6):null,p=read(i-1,0);
      if(t!==null){if(seg&&seg.t===t&&seg.z===i-1)seg.z=i;else{finish();seg={a:i,z:i,t};}}else finish();
      if(c===null||h===null||l===null)continue;
      const col=p===null?(o===null||c>=o?'#3fb950':'#f85149'):c>=p?'#3fb950':'#f85149';
      const xx=x(i);
      if(o!==null&&o>=l-0.00001&&o<=h+0.00001){
        candleCount++;
        const bodyTop=y(Math.max(o,c)),bodyBottom=y(Math.min(o,c)),bh=Math.max(1,bodyBottom-bodyTop);
        // Hollow candles: fill based on open/close; color based on previous close.
        ranges+='<g class="hollow-candle"><line x1="'+xx+'" x2="'+xx+'" y1="'+y(h)+'" y2="'+bodyTop+'" stroke="'+col+'" stroke-width="1"/><line x1="'+xx+'" x2="'+xx+'" y1="'+(bodyTop+bh)+'" y2="'+y(l)+'" stroke="'+col+'" stroke-width="1"/><rect x="'+(xx-bw/2)+'" y="'+bodyTop+'" width="'+bw+'" height="'+bh+'" fill="'+(c>=o?'#0d1117':col)+'" stroke="'+col+'" stroke-width="1"/></g>';
      }else{
        rangeCount++;
        ranges+='<g class="hlc-fallback"><line x1="'+xx+'" x2="'+xx+'" y1="'+y(h)+'" y2="'+y(l)+'" stroke="'+col+'" stroke-width="1"/><line x1="'+xx+'" x2="'+(xx+bw/2)+'" y1="'+y(c)+'" y2="'+y(c)+'" stroke="'+col+'" stroke-width="1"/></g>';
      }
    }
    finish();
    function path(k){let p='',active=false;for(let i=start;i<=end;i++){const v=read(i,k);if(v===null){active=false;continue;}p+=(active?'L':'M')+x(i).toFixed(2)+','+y(v).toFixed(2);active=true;}return p;}
    const lines=[[3,'#f5b942',1.6],[4,'#f87171',1.6]].map(([k,col,w])=>'<path d="'+path(k)+'" fill="none" stroke="'+col+'" stroke-width="'+w+'" stroke-linejoin="round"/>').join('');
    const svg='<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="Daily price, EMA 10 and 20, Darvas upper levels through '+date+'">'+grid+levels+ranges+lines+'</svg>';
    const values='<div class="price-chart-values"><span style="color:#e6edf3">Close ₹'+f(read(last,0))+'</span><span style="color:#f5b942">10 EMA ₹'+f(read(last,3))+'</span><span style="color:#f87171">20 EMA ₹'+f(read(last,4))+'</span><span style="color:#22c55e">Darvas top ₹'+f(read(last,5))+'</span><span style="color:#8b949e">'+candleCount+' hollow-style candles'+(rangeCount?' · '+rangeCount+' HLC bars (open unavailable)':'')+'</span><span style="color:#8b949e">'+dates[start]+' → '+date+(last!==end?' · last valid '+dates[last]:'')+'</span></div>';
    return '<div class="rsi-large-chart">'+svg+values+'</div>';
  }
  async function chart(symbol,date,size){
    const m=index();if(!m)throw Error('Price charts not generated. Run price_chart_data.py.');
    const cacheDate=window.RS_DATA?.price_meta?.latest_cache_date;
    if(cacheDate&&m.latest_cache_date!==cacheDate)throw Error('Price charts need refresh. Run price_chart_data.py.');
    return render(await load(symbol,m),m.dates,date,size,m.version);
  }
  return {chart,render,calendarStart};
})();
