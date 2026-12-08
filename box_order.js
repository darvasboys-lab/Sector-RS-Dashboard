/* Reorder real dashboard panels without recreating them or losing listeners. */
const dashboardBoxOrder = (() => {
  const KEY='SectorRS.boxOrder.v1';
  function normalize(saved,defaults){
    const valid=new Set(defaults),seen=new Set(),result=[];
    for(const id of [...(Array.isArray(saved)?saved:[]),...defaults]){
      if(valid.has(id)&&!seen.has(id)){seen.add(id);result.push(id);}
    }
    return result;
  }
  function mount(){
    const bar=document.querySelector('.top-bar');if(!bar)return;
    const dual=document.querySelector('.dual-boxes');
    if(dual){
      const children=Array.from(dual.children);
      if(children.length===2){children[0].id='holdingSectorsBox';children[1].id='flatRsiBox';dual.before(...children);dual.remove();}
    }
    const grid=document.querySelector('body > .grid');if(grid)grid.id='sectorWorkspaceBox';
    const labels={recommendationJournalPanel:'Recommendation Journal',sectorCatchupPanel:'Sector Catch-Up Radar',strategyLabPanel:'Strategy Research Lab',marketSuggestionsPanel:'Market Suggestions',sectorRsWatchlist:'My Watchlist',eligibilityBox:'Global Eligibility',breadthBar:'Market Breadth',actionBar:'Market Action Plan',
      trendRidersPanel:'10 EMA Trend Riders',resilientPanel:'Resilient Leaders',ema20SmartPanel:'20 EMA Smart',
      cleanRsiPanel:'Clean RSI Cross',holdingSectorsBox:'Sector RS Holding Up',flatRsiBox:'Flat Price + Rising RSI',
      sectorWorkspaceBox:'Sector Rankings + Stock Detail'};
    const nodes=new Map(Array.from(document.body.children).filter(n=>Object.hasOwn(labels,n.id)).map(n=>[n.id,n]));
    const defaults=Array.from(nodes.keys());if(!defaults.length)return;
    const host=document.createElement('div');host.id='dashboardBoxes';bar.after(host);
    const style=document.createElement('style');
    style.textContent='#dashboardBoxes{display:grid;grid-template-columns:1fr 1.15fr;column-gap:16px;row-gap:0;align-items:start}#dashboardBoxes>[hidden]{display:none!important}#dashboardBoxes>.mini-card{margin-bottom:18px;min-width:0}#dashboardBoxes>*{min-width:0;grid-column:1/-1}#dashboardBoxes>.box-order-half{grid-column:auto}@media(max-width:900px){#dashboardBoxes{grid-template-columns:1fr}#dashboardBoxes>.box-order-half{grid-column:1/-1}}#boxOrderDialog{color:#e6edf3;background:#161b22;border:1px solid #30363d;border-radius:12px;width:min(520px,90vw);max-height:85vh;overflow:auto;padding:18px}#boxOrderDialog::backdrop{background:rgba(0,0,0,.65)}#boxOrderList>div{display:flex;gap:6px;align-items:center;border-bottom:1px solid #30363d;padding:7px 0}#boxOrderList>div>span{flex:1}#boxOrderList>div[draggable=true]{cursor:grab}';
    document.head.append(style);
    let saved;try{saved=JSON.parse(localStorage.getItem(KEY)||'null');}catch(_){}
    let order=normalize(saved,defaults);
    const mini=id=>id==='holdingSectorsBox'||id==='flatRsiBox';
    function apply(){
      const paired=Math.abs(order.indexOf('holdingSectorsBox')-order.indexOf('flatRsiBox'))===1&&nodes.has('holdingSectorsBox')&&nodes.has('flatRsiBox');
      order.forEach(id=>{const node=nodes.get(id);node.classList.toggle('box-order-half',paired&&mini(id));host.append(node);});
    }
    apply();
    // Top section shortcuts navigate rather than accidentally collapsing an
    // already-open panel. Existing in-panel Collapse buttons still work.
    const shortcuts={'My Watchlist':'sectorRsWatchlist','20 EMA Smart':'ema20SmartPanel','Clean RSI Cross':'cleanRsiPanel','10 EMA Riders':'trendRidersPanel','Resilient Leaders':'resilientPanel','Sector Catch-Up':'sectorCatchupPanel','Market Suggestions':'marketSuggestionsPanel','Strategy Research Lab':'strategyLabPanel','Journal':'recommendationJournalPanel'};
    function targetFor(btn){return nodes.get(btn.getAttribute('aria-controls'))||nodes.get(shortcuts[btn.textContent.trim().replace(/\s*[▸▾]\s*$/,'')]);}
    function jump(node){
      requestAnimationFrame(()=>{if(!node.hidden){
        node.scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'});
      }});
    }
    for(const btn of bar.querySelectorAll('button')){
      const node=targetFor(btn);if(!node)continue;
      btn.title='Open and scroll to '+labels[node.id];
      node.style.scrollMarginTop='16px';
    }
    bar.addEventListener('click',e=>{
      const btn=e.target.closest('button');if(!btn||!bar.contains(btn))return;
      const node=targetFor(btn);if(!node)return;
      if(!node.hidden){e.preventDefault();e.stopImmediatePropagation();}
      jump(node);
    },true);
    const button=document.createElement('button');button.type='button';button.textContent='⚙ Box Order';bar.insertBefore(button,document.getElementById('hint'));
    const dialog=document.createElement('dialog');dialog.id='boxOrderDialog';
    dialog.innerHTML='<div class="mini-hdr"><h3>Arrange dashboard boxes</h3><button id="boxOrderDone" style="margin-left:auto">Done</button></div><div class="sub">Drag rows or use ↑ / ↓. Changes apply immediately and are saved in this browser. The sector rankings and stock detail stay together.</div><div id="boxOrderList"></div><div class="mini-hdr" style="margin-top:12px"><button id="boxOrderReset">Reset default order</button><span id="boxOrderStatus" class="sub" style="margin:0" aria-live="polite"></span></div>';
    document.body.append(dialog);
    const list=dialog.querySelector('#boxOrderList'),status=dialog.querySelector('#boxOrderStatus');
    let dragging=null;
    function save(){try{localStorage.setItem(KEY,JSON.stringify(order));status.textContent='Order saved';}catch(_){status.textContent='Browser storage unavailable; order only for this session';}}
    function move(from,to){if(from<0||to<0||from>=order.length||to>=order.length||from===to)return;const [id]=order.splice(from,1);order.splice(to,0,id);apply();draw();save();}
    function draw(){
      list.replaceChildren();
      order.forEach((id,i)=>{
        const row=document.createElement('div');row.draggable=true;
        const name=document.createElement('span');name.textContent=(i+1)+'. '+labels[id];row.append(name);
        for(const [delta,icon,label] of [[-1,'↑','Move up'],[1,'↓','Move down']]){
          const b=document.createElement('button');b.type='button';b.textContent=icon;b.title=label;b.setAttribute('aria-label',label+' '+labels[id]);b.disabled=i+delta<0||i+delta>=order.length;b.onclick=()=>move(i,i+delta);row.append(b);
        }
        row.ondragstart=e=>{dragging=id;e.dataTransfer.setData('text/plain',id);e.dataTransfer.effectAllowed='move';};
        row.ondragover=e=>{e.preventDefault();e.dataTransfer.dropEffect='move';};
        row.ondrop=e=>{e.preventDefault();if(dragging)move(order.indexOf(dragging),i);dragging=null;};
        row.ondragend=()=>{dragging=null;};list.append(row);
      });
    }
    button.onclick=()=>{draw();dialog.showModal();};
    dialog.querySelector('#boxOrderDone').onclick=()=>dialog.close();
    dialog.querySelector('#boxOrderReset').onclick=()=>{order=[...defaults];apply();draw();save();};
  }
  document.addEventListener('DOMContentLoaded',mount);
  return {normalize};
})();
