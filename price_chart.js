/* Six calendar months of actual cached HLC (not invented OHLC candles). */
const priceChart=(()=>{
  window.SECTOR_PRICE_CHART_CACHE=Object.create(null);
  const pending=new Map(),decoded=new Map();
  const note=s=>'<div class="rsi-mini-note">'+s+'</div>';
  function index(){
    const m=window.PRICE_CHART_INDEX;
    return m?.version===1&&Array.isArray(m.dates)&&m.fields?.join(',')==='close,high,low,ema10,ema20,darvas_top,darvas_bottom'&&/^g[0-9a-f]{32}$/.test(m.generation)?m:null;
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
  function render(view,dates,date,size={}){
    const end=lowerBound(dates,date);
    if(end>=dates.length||dates[end]!==date)return note('No price data for selected replay date.');
    const start=lowerBound(dates,calendarStart(date));
    const W=Math.max(240,Math.round(size.width||960)),H=Math.max(140,Math.round(size.height||620));
    const L=W<500?50:76,R=14,T=18,B=35;
    const read=(i,k)=>{if(i<0||i>=dates.length)return null;const v=view.getFloat32((i*7+k)*4,true);return Number.isFinite(v)&&v>0?v:null;};
    let lo=Infinity,hi=-Infinity,last=-1;
    for(let i=start;i<=end;i++){if(read(i,0)===null)continue;last=i;for(let k=0;k<7;k++){const v=read(i,k);if(v!==null){lo=Math.min(lo,v);hi=Math.max(hi,v);}}}
    if(last<0)return note('No valid prices in six-month window.');
    const span=Math.max(hi-lo,hi*.01,.01);lo=Math.max(0,lo-span*.065);hi+=span*.065;
    const x=i=>L+(W-L-R)*(i-start)/Math.max(1,end-start);
    const y=v=>T+(H-T-B)*(hi-v)/(hi-lo);
    const f=v=>Number.isFinite(v)?v.toFixed(2):'—';
    let grid='',ranges='',boxes='',marks='';
    const nt=Math.max(3,Math.min(8,Math.floor((H-T-B)/55)));
    for(let j=0;j<=nt;j++){const v=lo+(hi-lo)*j/nt,py=y(v);grid+='<line x1="'+L+'" x2="'+(W-R)+'" y1="'+py+'" y2="'+py+'" stroke="#252d39"/><text x="'+(L-7)+'" y="'+(py+4)+'" text-anchor="end" fill="#aeb9c7" font-size="12">'+f(v)+'</text>';}
    const ticks=Math.max(2,Math.min(8,Math.floor((W-L-R)/105)));
    for(const i of new Set(Array.from({length:ticks},(_,j)=>Math.round(start+(end-start)*j/(ticks-1))))){
      grid+='<line x1="'+x(i)+'" x2="'+x(i)+'" y1="'+T+'" y2="'+(H-B)+'" stroke="#252d39"/><text x="'+x(i)+'" y="'+(H-10)+'" text-anchor="'+(i===start?'start':i===end?'end':'middle')+'" fill="#aeb9c7" font-size="12">'+dates[i].slice(5)+'</text>';
    }
    const bw=Math.max(1,Math.min(4,(W-L-R)/Math.max(1,end-start)*.60));
    let seg=null;
    function finish(){if(!seg)return;const a=Math.max(L,x(seg.a)-bw/2),b=Math.min(W-R,x(seg.z)+bw/2);boxes+='<rect x="'+a+'" y="'+y(seg.t)+'" width="'+Math.max(1,b-a)+'" height="'+Math.max(1,y(seg.b)-y(seg.t))+'" fill="#38bdf8" fill-opacity=".07" stroke="#38bdf8" stroke-opacity=".8" stroke-dasharray="5 3"/>';seg=null;}
    for(let i=start;i<=end;i++){
      const c=read(i,0),h=read(i,1),l=read(i,2),t=read(i,5),b=read(i,6),p=read(i-1,0),pt=read(i-1,5);
      if(t!==null&&b!==null&&t>b){if(seg&&seg.t===t&&seg.b===b&&seg.z===i-1)seg.z=i;else{finish();seg={a:i,z:i,t,b};}}else finish();
      if(c===null||h===null||l===null)continue;
      const col=p===null?'#8b949e':c>=p?'#3fb950':'#f85149';
      ranges+='<line x1="'+x(i)+'" x2="'+x(i)+'" y1="'+y(h)+'" y2="'+y(l)+'" stroke="'+col+'" stroke-width="'+bw+'" stroke-opacity=".75"/>';
      if(t!==null&&p!==null&&pt!==null&&c>t&&p<=pt)marks+='<circle cx="'+x(i)+'" cy="'+y(c)+'" r="4" fill="#3fb950" stroke="#0d1117" stroke-width="1"/>';
    }
    finish();
    function path(k){let p='',active=false;for(let i=start;i<=end;i++){const v=read(i,k);if(v===null){active=false;continue;}p+=(active?'L':'M')+x(i).toFixed(2)+','+y(v).toFixed(2);active=true;}return p;}
    const lines=[[0,'#e6edf3',1.7],[3,'#f5b942',2.1],[4,'#f87171',2.1]].map(([k,col,w])=>'<path d="'+path(k)+'" fill="none" stroke="'+col+'" stroke-width="'+w+'" stroke-linejoin="round"/>').join('');
    const svg='<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="Daily HLC, EMA 10 and 20, confirmed Darvas boxes through '+date+'">'+grid+boxes+ranges+lines+marks+'</svg>';
    const values='<div class="price-chart-values"><span style="color:#e6edf3">Close ₹'+f(read(last,0))+'</span><span style="color:#f5b942">10 EMA ₹'+f(read(last,3))+'</span><span style="color:#f87171">20 EMA ₹'+f(read(last,4))+'</span><span style="color:#38bdf8">Darvas ₹'+f(read(last,6))+'–₹'+f(read(last,5))+'</span><span style="color:#8b949e">'+dates[start]+' → '+date+(last!==end?' · last valid '+dates[last]:'')+'</span></div>';
    return '<div class="rsi-large-chart">'+svg+values+'</div>';
  }
  async function chart(symbol,date,size){
    const m=index();if(!m)throw Error('Price charts not generated. Run price_chart_data.py.');
    const cacheDate=window.RS_DATA?.price_meta?.latest_cache_date;
    if(cacheDate&&m.latest_cache_date!==cacheDate)throw Error('Price charts need refresh. Run price_chart_data.py.');
    return render(await load(symbol,m),m.dates,date,size);
  }
  return {chart,render,calendarStart};
})();
