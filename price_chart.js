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
  function rsiReader(symbol){
    const raw=window.RS_DATA?.rsi_charts;
    if(!raw||raw.version!==1||!Object.hasOwn(raw.series,symbol))return null;
    try{
      const bytes=Uint8Array.from(atob(raw.series[symbol]),c=>c.charCodeAt(0));
      if(bytes.length!==raw.dates.length*4)return null;
      const v=new DataView(bytes.buffer),offset=new Map(raw.dates.map((d,i)=>[d,i]));
      return (d,k)=>{const i=offset.get(d);if(i===undefined)return null;const n=v.getUint16(i*4+k*2,true);return n<=1000?n/10:null;};
    }catch(_){return null;}
  }
  function render(view,dates,date,size={},version=2,rsi=null){
    const end=lowerBound(dates,date);
    if(end>=dates.length||dates[end]!==date)return note('No price data for selected replay date.');
    const start=lowerBound(dates,calendarStart(date));
    const W=Math.max(240,Math.round(size.width||960)),H=Math.max(140,Math.round(size.height||620));
    const L=12,R=W<500?60:76,T=18,B=30;
    const priceBottom=rsi?Math.round(H*.68):H-B,rsiTop=priceBottom+12,rsiBottom=H-B;
    const right=W-R,space=Math.max(12,(right-L)*.10);
    const read=(i,k)=>{if(i<0||i>=dates.length)return null;const v=view.getFloat32((i*7+k)*4,true);return Number.isFinite(v)&&v>0?v:null;};
    let lo=Infinity,hi=-Infinity,last=-1;
    for(let i=start;i<=end;i++){if(read(i,0)===null)continue;last=i;for(let k=0;k<(version===2?7:6);k++){const v=read(i,k);if(v!==null){lo=Math.min(lo,v);hi=Math.max(hi,v);}}}
    if(last<0)return note('No valid prices in six-month window.');
    const span=Math.max(hi-lo,hi*.01,.01);lo=Math.max(0,lo-span*.065);hi+=span*.065;
    const x=i=>L+(right-L-space)*(i-start)/Math.max(1,end-start);
    const y=v=>T+(priceBottom-T)*(hi-v)/(hi-lo);
    const f=v=>Number.isFinite(v)?v.toFixed(2):'—';
    let grid='',ranges='',levels='',candleCount=0,rangeCount=0;
    const nt=Math.max(3,Math.min(8,Math.floor((priceBottom-T)/55)));
    for(let j=0;j<=nt;j++){const v=lo+(hi-lo)*j/nt,py=y(v);grid+='<line x1="'+L+'" x2="'+right+'" y1="'+py+'" y2="'+py+'" stroke="#242424"/><text x="'+(right+7)+'" y="'+(py+4)+'" fill="#b5b5b5" font-size="12">'+f(v)+'</text>';}
    const ticks=Math.max(2,Math.min(8,Math.floor((W-L-R)/105)));
    for(const i of new Set(Array.from({length:ticks},(_,j)=>Math.round(start+(end-start)*j/(ticks-1))))){
      grid+='<line x1="'+x(i)+'" x2="'+x(i)+'" y1="'+T+'" y2="'+(H-B)+'" stroke="#242424"/><text x="'+x(i)+'" y="'+(H-10)+'" text-anchor="'+(i===start?'start':i===end?'end':'middle')+'" fill="#aeb9c7" font-size="12">'+dates[i].slice(5)+'</text>';
    }
    const bw=Math.max(1,Math.min(12,(right-L-space)/Math.max(1,end-start)*.72));
    // One continuous upper-level step path. Gaps are never bridged.
    let stepPath='',previousTop=null;
    for(let i=start;i<=end;i++){
      const t=read(i,5);
      if(t===null){previousTop=null;continue;}
      const xx=x(i).toFixed(2),yy=y(t).toFixed(2);
      stepPath+=previousTop===null?'M'+xx+','+yy:'H'+xx+(t!==previousTop?'V'+yy:'');
      previousTop=t;
    }
    if(previousTop!==null)stepPath+='H'+Math.min(right,x(end)+bw/2).toFixed(2);
    levels='<path class="darvas-top" d="'+stepPath+'" fill="none" stroke="#238b34" stroke-width="1.15" stroke-linejoin="round"/>';
    for(let i=start;i<=end;i++){
      const c=read(i,0),h=read(i,1),l=read(i,2),t=read(i,5),o=version===2?read(i,6):null,p=read(i-1,0);
      if(c===null||h===null||l===null)continue;
      const col=p===null?(o===null||c>=o?'#26a69a':'#f23645'):c>=p?'#26a69a':'#f23645';
      const xx=x(i);
      if(o!==null&&o>=l-0.00001&&o<=h+0.00001){
        candleCount++;
        const bodyTop=y(Math.max(o,c)),bodyBottom=y(Math.min(o,c)),bh=Math.max(1,bodyBottom-bodyTop);
        // Hollow candles: fill based on open/close; color based on previous close.
        ranges+='<g class="hollow-candle"><line x1="'+xx+'" x2="'+xx+'" y1="'+y(h)+'" y2="'+bodyTop+'" stroke="'+col+'" stroke-width="1"/><line x1="'+xx+'" x2="'+xx+'" y1="'+(bodyTop+bh)+'" y2="'+y(l)+'" stroke="'+col+'" stroke-width="1"/><rect x="'+(xx-bw/2)+'" y="'+bodyTop+'" width="'+bw+'" height="'+bh+'" fill="'+(c>=o?'#111111':col)+'" stroke="'+col+'" stroke-width="1"/></g>';
      }else{
        rangeCount++;
        ranges+='<g class="hlc-fallback"><line x1="'+xx+'" x2="'+xx+'" y1="'+y(h)+'" y2="'+y(l)+'" stroke="'+col+'" stroke-width="1"/><line x1="'+xx+'" x2="'+(xx+bw/2)+'" y1="'+y(c)+'" y2="'+y(c)+'" stroke="'+col+'" stroke-width="1"/></g>';
      }
    }
    function path(k){let p='',active=false;for(let i=start;i<=end;i++){const v=read(i,k);if(v===null){active=false;continue;}p+=(active?'L':'M')+x(i).toFixed(2)+','+y(v).toFixed(2);active=true;}return p;}
    const lines=[[3,'#65d928',1.3],[4,'#e0e0e0',1.3]].map(([k,col,w])=>'<path d="'+path(k)+'" fill="none" stroke="'+col+'" stroke-width="'+w+'" stroke-linejoin="round"/>').join('');
    function tag(value,yy,col,txtColor='#111111'){
      if(value===null)return '';
      return '<rect x="'+right+'" y="'+(yy-8)+'" width="'+R+'" height="16" fill="'+col+'"/><text x="'+(right+4)+'" y="'+(yy+4)+'" font-size="11" fill="'+txtColor+'">'+f(value)+'</text>';
    }
    // Separate nearby price labels so that CMP, both EMAs and Darvas remain readable.
    const tags=[[read(last,0),'#f23645','#ffffff'],[read(last,3),'#65d928','#111111'],[read(last,4),'#e0e0e0','#111111'],[read(last,5),'#238b34','#ffffff']]
      .filter(t=>t[0]!==null).map(t=>({v:t[0],c:t[1],fg:t[2],yy:y(t[0])})).sort((a,b)=>a.yy-b.yy);
    if(read(last,0)!==null&&read(last-1,0)!==null&&read(last,0)>=read(last-1,0)){
      const cmp=tags.find(t=>t.c==='#f23645');if(cmp)cmp.c='#26a69a';
    }
    for(let i=0;i<tags.length;i++)tags[i].yy=Math.max(T+8,tags[i].yy,i?tags[i-1].yy+16:T+8);
    for(let i=tags.length-1;i>=0;i--)tags[i].yy=Math.min(tags[i].yy,i===tags.length-1?priceBottom-8:tags[i+1].yy-16);
    let labels=tags.map(t=>tag(t.v,t.yy,t.c,t.fg)).join('');
    const cmp=read(last,0);
    if(cmp!==null)grid+='<line x1="'+L+'" x2="'+right+'" y1="'+y(cmp)+'" y2="'+y(cmp)+'" stroke="#888" stroke-opacity=".45" stroke-dasharray="2 4"/>';
    let lower='';
    if(rsi){
      let mn=Infinity,mx=-Infinity;
      for(let i=start;i<=end;i++)for(let k=0;k<2;k++){const v=rsi(dates[i],k);if(v!==null){mn=Math.min(mn,v);mx=Math.max(mx,v);}}
      lower='<line x1="'+L+'" x2="'+right+'" y1="'+(priceBottom+5)+'" y2="'+(priceBottom+5)+'" stroke="#353535"/>';
      if(Number.isFinite(mn)){
        const pad=Math.max(2,(mx-mn)*.14),mid=(mn+mx)/2;
        const rl=Math.max(0,Math.min(mn-pad,mid-3)),rh=Math.min(100,Math.max(mx+pad,mid+3));
        const ry=v=>rsiTop+(rsiBottom-rsiTop)*(rh-v)/(rh-rl);
        for(let k=0;k<=3;k++){const v=rl+(rh-rl)*k/3,yy=ry(v);lower+='<line x1="'+L+'" x2="'+right+'" y1="'+yy+'" y2="'+yy+'" stroke="#242424"/><text x="'+(right+7)+'" y="'+(yy+4)+'" fill="#b5b5b5" font-size="11">'+f(v)+'</text>';}
        let ema='',active=false,segments='';
        for(let i=start;i<=end;i++){
          const v=rsi(dates[i],1);
          if(v===null)active=false;else{ema+=(active?'L':'M')+x(i).toFixed(2)+','+ry(v).toFixed(2);active=true;}
          if(i===start)continue;
          const p=rsi(dates[i-1],0),q=rsi(dates[i-1],1),a=rsi(dates[i],0),b=rsi(dates[i],1);
          if([p,q,a,b].some(v=>v===null))continue;
          const d0=p-q,d1=a-b,stroke=d=>d>=0?'#45c733':'#e23c48';
          const line=(x0,y0,x1,y1,col)=>'<line x1="'+x0+'" y1="'+y0+'" x2="'+x1+'" y2="'+y1+'" stroke="'+col+'" stroke-width="1.25"/>';
          if(d0*d1<0){const f=-d0/(d1-d0),xx=x(i-1)+(x(i)-x(i-1))*f,yy=ry(p+(a-p)*f);segments+=line(x(i-1),ry(p),xx,yy,stroke(d0))+line(xx,yy,x(i),ry(a),stroke(d1));}
          else segments+=line(x(i-1),ry(p),x(i),ry(a),stroke(d0||d1));
        }
        lower+='<path d="'+ema+'" fill="none" stroke="#e9d253" stroke-width="1.2"/>'+segments;
        const rv=rsi(date,0),ev=rsi(date,1);
        if(rv!==null&&ev!==null){
          let ya=ry(rv),yb=ry(ev);
          if(Math.abs(ya-yb)<16){if(ya<=yb){ya=Math.max(rsiTop+8,Math.min(ya,rsiBottom-24));yb=ya+16;}else{yb=Math.max(rsiTop+8,Math.min(yb,rsiBottom-24));ya=yb+16;}}
          lower+=tag(rv,ya,rv>=ev?'#45c733':'#e23c48')+tag(ev,yb,'#e9d253');
        }
      }else lower+='<text x="'+(L+10)+'" y="'+(rsiTop+20)+'" fill="#aaa" font-size="12">RSI history unavailable for this window</text>';
    }
    const svg='<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="Daily price, EMA 10 and 20, Darvas upper levels through '+date+'">'+grid+levels+ranges+lines+lower+labels+'</svg>';
    const values='<div class="price-chart-values"><span style="color:#e6edf3">Close ₹'+f(read(last,0))+'</span><span style="color:#65d928">10 EMA ₹'+f(read(last,3))+'</span><span style="color:#e0e0e0">20 EMA ₹'+f(read(last,4))+'</span><span style="color:#238b34">Darvas top ₹'+f(read(last,5))+'</span><span style="color:#8b949e">'+candleCount+' hollow-style candles'+(rangeCount?' · '+rangeCount+' HLC bars (open unavailable)':'')+'</span><span style="color:#8b949e">'+dates[start]+' → '+date+(last!==end?' · last valid '+dates[last]:'')+'</span></div>';
    return '<div class="rsi-large-chart">'+svg+values+'</div>';
  }
  async function chart(symbol,date,size){
    const m=index();if(!m)throw Error('Local stock chart index missing or invalid. In the SectorRS folder run price_chart_data.py, then Ctrl+F5.');
    const cacheDate=window.RS_DATA?.price_meta?.latest_cache_date;
    if(cacheDate&&m.latest_cache_date!==cacheDate)throw Error('Price charts need refresh. Run price_chart_data.py.');
    return render(await load(symbol,m),m.dates,date,size,m.version,rsiReader(symbol));
  }
  // Read only the existing lazy-loaded stock chart cache. Never use FYERS CMP
  // or a future replay bar as a completed close.
  function miniRender(view,dates,date,expected,version=2){
    if(!/^\d{4}-\d{2}-\d{2}$/.test(date)||!expected)return "";
    const end=lowerBound(dates,date);
    if(end>=dates.length||dates[end]!==date)return "";
    const read=(i,k)=>{if(i<0||i>=dates.length)return null;const v=view.getFloat32((i*7+k)*4,true);return Number.isFinite(v)&&v>0?v:null;};
    const match=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&Math.abs(a-b)<=Math.max(.005,Math.abs(b)*.000001);
    if(!match(read(end,0),expected.close)||!match(read(end,4),expected.ema20))return "";
    const d=new Date(date+"T00:00:00Z"),day=d.getUTCDate();
    d.setUTCDate(1);d.setUTCMonth(d.getUTCMonth()-1);
    d.setUTCDate(Math.min(day,new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+1,0)).getUTCDate()));
    const start=lowerBound(dates,d.toISOString().slice(0,10));
    if(end-start<1)return "";
    const bars=[],points=[];
    for(let i=start;i<=end;i++){
      const close=read(i,0),high=read(i,1),low=read(i,2),ema=read(i,4);
      if(close===null||high===null||low===null||high<close||close<low){bars.push(null);continue;}
      // v1 field 6 is Darvas bottom, NOT an opening price.
      const rawOpen=version===2?read(i,6):null;
      const open=rawOpen!==null&&rawOpen>=low&&rawOpen<=high?rawOpen:null;
      bars.push({i,close,high,low,open,ema});points.push(low,high);
      if(ema!==null)points.push(ema);
    }
    if(!bars.at(-1)||bars.filter(Boolean).length<2)return "";
    const mn=Math.min(...points),mx=Math.max(...points),pad=Math.max((mx-mn)*.09,mx*.001,.001);
    const lo=mn-pad,hi=mx+pad,W=300,H=74,L=6,R=6,T=4,B=12;
    const step=(W-L-R)/bars.length,bw=Math.max(1.5,Math.min(7,step*.66));
    const x=i=>L+step*(i-start+.5),y=v=>T+(H-T-B)*(hi-v)/(hi-lo),f=v=>v.toFixed(2);
    const guides=[.2,.5,.8].map(q=>'<line x1="'+L+'" x2="'+(W-R)+'" y1="'+f(T+(H-T-B)*q)+'" y2="'+f(T+(H-T-B)*q)+'" stroke="#e0e8ee" stroke-dasharray="2 4"/>').join("");
    let candles="",emaPath="",active=false,candleCount=0,hlcCount=0;
    for(const bar of bars){
      if(!bar){active=false;continue;}
      const {i,close,high,low,open,ema}=bar,xx=x(i),prev=read(i-1,0);
      const color=prev===null?(open===null?"#718294":close>=open?"#2f8f74":"#d75a5a"):close>=prev?"#2f8f74":"#d75a5a";
      const line=(x1,y1,x2,y2)=>'<line x1="'+f(x1)+'" y1="'+f(y1)+'" x2="'+f(x2)+'" y2="'+f(y2)+'" stroke="'+color+'" stroke-width=".9" vector-effect="non-scaling-stroke"/>';
      if(open!==null){
        candleCount++;
        const top=y(Math.max(open,close)),bottom=y(Math.min(open,close));
        const height=Math.max(.8,bottom-top),bodyY=top-(height-(bottom-top))/2;
        const fill=close>=open?"#ffffff":color;
        candles+='<g class="sg-mini-candle">'+line(xx,y(high),xx,top)+line(xx,bottom,xx,y(low))+'<rect x="'+f(xx-bw/2)+'" y="'+f(bodyY)+'" width="'+f(bw)+'" height="'+f(height)+'" fill="'+fill+'" stroke="'+color+'" stroke-width=".9" vector-effect="non-scaling-stroke"/></g>';
      }else{
        hlcCount++;
        candles+='<g class="sg-mini-hlc">'+line(xx,y(high),xx,y(low))+line(xx,y(close),xx+bw/2,y(close))+'</g>';
      }
      if(ema===null)active=false;else{emaPath+=(active?"L":"M")+f(xx)+","+f(y(ema));active=true;}
    }
    const label=s=>s.slice(8,10)+"/"+s.slice(5,7);
    const info=candleCount+" hollow-style candles; "+hlcCount+" HLC bars (opening price unavailable)";
    const name=hlcCount?(candleCount?"Candles / HLC":"HLC bars"):"Hollow candles";
    const svg='<svg viewBox="0 0 300 74" preserveAspectRatio="none" role="img" aria-label="One month of daily adjusted prices and EMA20 through '+date+'"><title>'+info+'</title>'+guides+candles+'<path class="sg-mini-ema" d="'+emaPath+'" fill="none" stroke="#c38b36" stroke-width="1.4" vector-effect="non-scaling-stroke" stroke-linejoin="round"/><text x="'+L+'" y="72" fill="#68798b" font-size="8">'+label(dates[start])+'</text><text x="'+(W-R)+'" y="72" text-anchor="end" fill="#68798b" font-size="8">'+label(date)+'</text></svg>';
    return '<div class="sg-mini-legend"><span class="sg-mini-key-candle" title="'+info+'">▭ '+name+'</span><span class="sg-mini-key-ema">━ EMA20</span><span class="sg-mini-period">1M · Daily</span></div>'+svg;
  }
  async function mini(symbol,date,expected){
    const m=index();if(!m||!expected)return "";
    const cacheDate=window.RS_DATA?.price_meta?.latest_cache_date;
    if(cacheDate&&m.latest_cache_date!==cacheDate)return "";
    return miniRender(await load(symbol,m),m.dates,date,expected,m.version);
  }
  // Same aligned adjusted-close cache used by Gem charts. No live quotes
  // or nearest-stock-day substitution for missing calendar endpoints.
  async function basketReturns(symbol,date,expected,bought){
    const m=index();
    if(!m||!expected?.fresh||m.latest_cache_date!==date)return {};
    const v=await load(symbol,m),dates=m.dates,end=lowerBound(dates,date);
    if(dates[end]!==date)return {};
    const read=i=>{
      if(i<0||i>=dates.length)return null;
      const c=v.getFloat32(i*28,true),h=v.getFloat32(i*28+4,true),l=v.getFloat32(i*28+8,true);
      return Number.isFinite(c)&&Number.isFinite(h)&&Number.isFinite(l)&&l>0&&l<=c&&c<=h?c:null;
    };
    const c=read(end);
    if(c===null||!Number.isFinite(expected.close)||Math.abs(c-expected.close)>Math.max(.005,Math.abs(expected.close)*.000001))return {};
    // Never include returns from before this confirmed purchase close.
    if(typeof bought!=="string"||bought>date)return {};
    const ret=i=>{if(i<0||i>end||dates[i]<bought)return null;const p=read(i);return p===null?null:100*(c/p-1);};
    const cutoff=(months,days=0)=>{
      const t=new Date(date+"T00:00:00Z"),day=t.getUTCDate();
      t.setUTCDate(1);t.setUTCMonth(t.getUTCMonth()-months);
      t.setUTCDate(Math.min(day,new Date(Date.UTC(t.getUTCFullYear(),t.getUTCMonth()+1,0)).getUTCDate()));
      t.setUTCDate(t.getUTCDate()-days);
      const d=t.toISOString().slice(0,10),i=lowerBound(dates,d);
      return dates[i]===d?i:i-1;
    };
    const bi=typeof bought==="string"?lowerBound(dates,bought):-1;
    return {"1d":ret(end-1),"3d":ret(end-3),"1w":ret(cutoff(0,7)),"1m":ret(cutoff(1)),"6m":ret(cutoff(6)),
      buy:bi>=0&&bi<=end&&dates[bi]===bought?ret(bi):null};
  }
  return {chart,render,calendarStart,mini,miniRender,basketReturns};
})();
