/* One-month actual daily index candles, no RSI. */
const marketIndexCharts=(()=>{
  const fmt=x=>Number.isFinite(x)?x.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}):'—';
  function startDate(date){
    const d=new Date(date+'T00:00:00Z'),day=d.getUTCDate();
    d.setUTCDate(1);d.setUTCMonth(d.getUTCMonth()-1);
    d.setUTCDate(Math.min(day,new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+1,0)).getUTCDate()));
    return d.toISOString().slice(0,10);
  }
  function select(rows,date){if(!/^\d{4}-\d{2}-\d{2}$/.test(date))return [];return rows.filter(r=>r[0]>=startDate(date)&&r[0]<=date);}
  function svg(rows){
    const W=360,H=132,L=5,R=48,T=7,B=17,right=W-R;
    const vals=rows.flatMap(r=>r.slice(1).filter(Number.isFinite));
    if(!vals.length)return '';
    const mn=Math.min(...vals),mx=Math.max(...vals),pad=Math.max((mx-mn)*.08,mx*.002),lo=mn-pad,hi=mx+pad;
    const x=i=>L+(right-L)/Math.max(1,rows.length)*(i+.5),y=v=>T+(H-B-T)*(hi-v)/(hi-lo),bw=Math.max(1.8,Math.min(10,(right-L)/rows.length*.65));
    let grid='',candles='',step='',prev=null;
    for(let i=0;i<4;i++){const v=lo+(hi-lo)*i/3,yy=y(v);grid+='<line x1="'+L+'" x2="'+right+'" y1="'+yy+'" y2="'+yy+'" stroke="#252525"/><text x="'+(right+4)+'" y="'+(yy+3)+'" font-size="9" fill="#8b949e">'+Math.round(v)+'</text>';}
    rows.forEach((r,i)=>{
      const [d,o,h,l,c,e10,e20,top]=r,xx=x(i);
      if(Number.isFinite(top)){step+=prev===null?'M'+xx+','+y(top):'H'+xx+(top!==prev?'V'+y(top):'');prev=top;}else prev=null;
      if(![o,h,l,c].every(Number.isFinite))return;
      const p=i?rows[i-1][4]:o,col=c>=p?'#26a69a':'#f23645',a=y(Math.max(c,o)),b=y(Math.min(c,o));
      candles+='<line x1="'+xx+'" x2="'+xx+'" y1="'+y(h)+'" y2="'+y(l)+'" stroke="'+col+'" stroke-width=".8"/><rect x="'+(xx-bw/2)+'" y="'+a+'" width="'+bw+'" height="'+Math.max(1,b-a)+'" fill="'+(c>=o?'#111111':col)+'" stroke="'+col+'" stroke-width=".9"/>';
    });
    const line=(k,color)=>{let d='',active=false;rows.forEach((r,i)=>{if(!Number.isFinite(r[k])){active=false;return;}d+=(active?'L':'M')+x(i)+','+y(r[k]);active=true;});return '<path d="'+d+'" fill="none" stroke="'+color+'" stroke-width="1.15"/>';};
    const dateText=d=>d.slice(8,10)+'/'+d.slice(5,7);
    return '<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="One-month daily hollow candle chart, EMA10, EMA20 and Darvas top">'+grid+'<path d="'+step+'" fill="none" stroke="#238b34" stroke-width="1"/>'+candles+line(5,'#65d928')+line(6,'#e0e0e0')+'<text x="'+L+'" y="'+(H-3)+'" fill="#8b949e" font-size="9">'+dateText(rows[0][0])+'</text><text x="'+right+'" y="'+(H-3)+'" text-anchor="end" fill="#8b949e" font-size="9">'+dateText(rows.at(-1)[0])+'</text></svg>';
  }
  function card(key,name,date){
    const raw=window.MARKET_INDEX_DATA?.indices?.[key],all=raw?.rows||[],rows=select(all,date),last=rows.at(-1);
    const title='<div class="b-index-name">'+name+'</div>';
    if(!last)return '<div class="b-index-card">'+title+'<div class="b-index-empty">Index data unavailable<br>Run market_index_data.py</div></div>';
    const prev=all[all.indexOf(last)-1],change=prev&&prev[4]>0?(last[4]/prev[4]-1)*100:null;
    return '<div class="b-index-card">'+title+'<div class="b-index-quote"><strong>'+fmt(last[4])+'</strong><span style="color:'+(change===null?'#8b949e':change>=0?'#3fb950':'#f85149')+'">'+(change===null?'—':(change>=0?'+':'')+change.toFixed(2)+'%')+'</span></div>'+svg(rows)+'<div class="b-index-date">'+(last[0]!==date?'Last available: ':'Daily close: ')+last[0]+'</div></div>';
  }
  return {card,select,svg,startDate};
})();
