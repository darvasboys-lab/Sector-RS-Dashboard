/* Top bar only: independent saved order, X/Y dimensions and text zoom.
   Move original DOM nodes; never replace quote, date or trading handlers. */
(()=>{
  "use strict";
  const KEY="SectorRS.topBarLayout.v1";
  const ITEMS=[
    ["brand",".sg-brand","Trinity title"],["cagr","#tmCagr","Backtest CAGR"],
    ["nifty","#tmNifty","Nifty 50"],["emerging","#tmEmerging","Emerging sectors"],
    ["mode","#modeBtn","Daily / weekly"],["previous","#prevBtn","Previous date"],
    ["date","#dateSelect","Date selector"],["next","#nextBtn","Next date"],
    ["latest","#latestBtn","Latest"],["hint","#hint","Data date / status"],
    ["fyers","#fyToolbar","Free quote controls"]
  ];
  const group=id=>id==="brand"?0:["nifty","cagr","emerging"].includes(id)?1:2;
  const IDS=ITEMS.map(r=>r[0]),clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
  const bounded=(x,a,b)=>Number.isFinite(x)?clamp(Math.round(x),a,b):null;
  function dims(v){return {w:bounded(v?.w,74,1800),h:bounded(v?.h,24,500),z:bounded(v?.z,70,150)??100};}
  function normalize(raw){
    const defaults=["brand","nifty","cagr","emerging","fyers","hint","mode","previous","date","next","latest"];
    const order=[...new Set([...(Array.isArray(raw?.order)?raw.order:defaults),...IDS].filter(x=>IDS.includes(x)))];
    const sizes=Object.fromEntries(IDS.map(id=>[id,{desktop:dims(raw?.sizes?.[id]?.desktop),mobile:dims(raw?.sizes?.[id]?.mobile)}]));
    return {version:1,order,sizes,style:raw?.style==="freeform"?"freeform":"apple"};
  }
  function move(order,id,target){
    if(id===target||!order.includes(id)||!order.includes(target))return [...order];
    const next=order.filter(x=>x!==id);next.splice(order.indexOf(target),0,id);return next;
  }
  function resize(before,start,dx,dy,axis){
    const v=dims(before);
    if(axis.includes("x"))v.w=bounded(start.w+dx,74,1800);
    if(axis.includes("y"))v.h=bounded(start.h+dy,24,500);
    return v;
  }
  function mount(){
    const bar=document.querySelector("body[data-strategy-g-focus='true'] .top-bar");
    if(!bar||bar.querySelector(".tm-top-customizer"))return;
    const panels=new Map(),mobile=window.matchMedia("(max-width:700px)");
    let state=normalize(null),editing=false,gesture=null,stored=true;
    const pref=window.trinityLedger?.preferenceKey;
    let storageKey=pref?null:KEY;
    if(pref)window.addEventListener("trinityPreferences",()=>{
      storageKey=pref(KEY);
      try{state=normalize(JSON.parse(localStorage.getItem(storageKey)||"null"));apply();}catch{}
    },{once:true});
    if(!pref)try{state=normalize(JSON.parse(localStorage.getItem(KEY)||"null"));}catch(_){stored=false;}
    const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined)n.textContent=txt;return n;};
    const btn=(txt,label)=>{const n=el("button","",txt);n.type="button";n.title=label;n.setAttribute("aria-label",label);return n;};
    const tools=el("div","tm-top-customizer"),toggle=btn("Customize top bar","Customize top bar order, size and text"),reset=btn("Reset top bar","Reset only top bar customization"),notice=el("span","tm-top-notice",stored?"":"Browser storage unavailable");
    toggle.setAttribute("aria-pressed","false");reset.hidden=true;notice.setAttribute("role","status");
    tools.append(toggle,reset,notice);
    const menu=el("details","tm-apple-menu"),summary=el("summary","","•••");
    summary.title="Dashboard settings and actions";summary.setAttribute("aria-label","Dashboard settings and actions");
    const menuBody=el("div","tm-apple-menu-body"),menuTitle=el("strong","","Dashboard controls");
    const styleButton=btn("Freeform layout","Switch between Apple Glass rows and unrestricted layout");
    const done=btn("Done · save top bar","Finish top bar customization");
    done.className="tm-apple-done";done.hidden=true;
    const breaks=[el("div","tm-apple-break"),el("div","tm-apple-break")];
    breaks.forEach((n,i)=>{n.style.order=i===0?"9":"39";n.setAttribute("aria-hidden","true");});
    menuBody.append(menuTitle,styleButton);menu.append(summary,menuBody);
    document.addEventListener("pointerdown",e=>{if(menu.open&&!menu.contains(e.target))menu.open=false;});
    menu.addEventListener("keydown",e=>{if(e.key==="Escape"){menu.open=false;summary.focus();}});

    const profile=()=>mobile.matches?"mobile":"desktop";
    const size=id=>state.sizes[id][profile()];
    function save(){
      try{if(!storageKey)return;localStorage.setItem(storageKey,JSON.stringify(state));stored=true;notice.textContent=editing?"Saved automatically":"Top bar saved";}
      catch(_){stored=false;notice.textContent="Browser storage unavailable · session only";}
    }
    function applySize(id){
      const item=panels.get(id);if(!item)return;
      const v=size(id),{wrap,content,zoom,dim}=item;
      wrap.classList.toggle("tm-top-width",v.w!==null);
      content.classList.toggle("tm-top-height",v.h!==null);
      if(v.w===null)wrap.style.removeProperty("--tm-top-w");else wrap.style.setProperty("--tm-top-w",v.w+"px");
      if(v.h===null)content.style.removeProperty("--tm-top-h");else content.style.setProperty("--tm-top-h",v.h+"px");
      zoom.style.zoom=String(v.z/100);
      zoom.style.width=v.w===null?"":(10000/v.z)+"%";
      dim.textContent=(v.w===null?"Auto W":v.w+"px")+" · "+(v.h===null?"Auto H":v.h+"px")+" · "+v.z+"%";
    }
    function applyOrder(){
      const apple=state.style==="apple";
      bar.classList.toggle("tm-apple-glass",apple);
      styleButton.textContent=apple?"Switch to freeform layout":"Switch to Apple Glass";
      menu.style.order=apple?"1":"91";done.style.order=apple?"2":"90";
      for(const [i,id] of state.order.entries()){
        const item=panels.get(id);if(!item)continue;
        item.wrap.style.order=String(apple?(group(id)===0?0:group(id)===1?10+i:40+i):i);
        item.left.disabled=i===0;item.right.disabled=i===state.order.length-1;
      }
    }
    function apply(){applyOrder();for(const id of panels.keys())applySize(id);}
    function reorder(id,target){if(state.style==="apple"&&group(id)!==group(target))state.style="freeform";state.order=move(state.order,id,target);applyOrder();save();}
    function finish(cancel=false){
      if(!gesture)return;
      const g=gesture;gesture=null;
      for(const p of panels.values())p.wrap.classList.remove("tm-top-drop","tm-top-dragging");
      if(g.axis==="move"){if(!cancel&&g.target)reorder(g.id,g.target);}
      else if(cancel){state.sizes[g.id][g.profile]=g.before;applySize(g.id);}else save();
    }
    function wire(handle,id,axis){
      handle.addEventListener("pointerdown",e=>{
        if(!editing||gesture||e.button!==0)return;
        const item=panels.get(id),r=item.wrap.getBoundingClientRect(),cr=item.content.getBoundingClientRect();
        gesture={id,axis,pointerId:e.pointerId,profile:profile(),x:e.clientX,y:e.clientY,start:{w:r.width,h:cr.height},before:{...size(id)},target:null};
        handle.setPointerCapture(e.pointerId);item.wrap.classList.add("tm-top-dragging");e.preventDefault();
      });
      handle.addEventListener("pointermove",e=>{
        const g=gesture;if(!g||g.pointerId!==e.pointerId)return;
        if(g.axis==="move"){
          const hit=document.elementFromPoint(e.clientX,e.clientY)?.closest("[data-tm-top-id]");
          g.target=hit&&hit.dataset.tmTopId!==g.id?hit.dataset.tmTopId:null;
          for(const [key,p] of panels)p.wrap.classList.toggle("tm-top-drop",key===g.target);
        }else{
          state.sizes[g.id][g.profile]=resize(g.before,g.start,e.clientX-g.x,e.clientY-g.y,g.axis);applySize(g.id);
        }
        e.preventDefault();
      });
      for(const [event,cancel] of [["pointerup",false],["pointercancel",true],["lostpointercapture",true]])handle.addEventListener(event,e=>{if(gesture?.pointerId===e.pointerId)finish(cancel);});
      handle.addEventListener("keydown",e=>{
        if(!editing||gesture||!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(e.key))return;
        if(axis==="move"){e.preventDefault();const delta=e.key==="ArrowLeft"||e.key==="ArrowUp"?-1:1;const target=state.order[state.order.indexOf(id)+delta];if(target)reorder(id,target);return;}
        const dx=e.key==="ArrowLeft"?-10:e.key==="ArrowRight"?10:0,dy=e.key==="ArrowUp"?-8:e.key==="ArrowDown"?8:0;
        if((dx&&!axis.includes("x"))||(dy&&!axis.includes("y")))return;
        e.preventDefault();const item=panels.get(id);
        state.sizes[id][profile()]=resize(size(id),{w:item.wrap.getBoundingClientRect().width,h:item.content.getBoundingClientRect().height},dx,dy,dx?"x":"y");applySize(id);save();
      });
    }
    for(const [id,selector,label] of ITEMS){
      const node=bar.querySelector(selector);if(!node||node.parentElement!==bar)continue;
      const wrap=el("div","tm-top-item");wrap.dataset.tmTopId=id;
      const content=el("div","tm-top-content"),zoom=el("div","tm-top-zoom"),edit=el("div","tm-top-edit");edit.hidden=true;
      const drag=btn("⠿ "+label,"Drag to move "+label);drag.className="tm-top-drag";
      const dim=el("span","tm-top-dim"),left=btn("←","Move "+label+" earlier"),right=btn("→","Move "+label+" later");
      const auto=btn("Reset","Reset this item's dimensions and text size");
      left.onclick=()=>{const target=state.order[state.order.indexOf(id)-1];if(target)reorder(id,target);};
      right.onclick=()=>{const target=state.order[state.order.indexOf(id)+1];if(target)reorder(id,target);};
      auto.onclick=()=>{state.sizes[id][profile()]=dims(null);applySize(id);save();};
      const smaller=btn("A−","Smaller text and content"),larger=btn("A+","Larger text and content");
      for(const [b,d] of [[smaller,-5],[larger,5]])b.onclick=()=>{size(id).z=clamp(size(id).z+d,70,150);applySize(id);save();};
      edit.append(drag,dim,left,right,smaller,larger,auto);
      for(const [axis,txt,label2] of [["x","↔","Resize width"],["y","↕","Resize height"],["xy","↘","Resize width and height"]]){
        const handle=btn(txt,label2+" of "+label);handle.className="tm-top-handle tm-top-handle-"+axis;edit.append(handle);wire(handle,id,axis);
      }
      node.before(wrap);zoom.append(node);content.append(zoom);wrap.append(content,edit);
      panels.set(id,{wrap,content,zoom,edit,dim,left,right});wire(drag,id,"move");
    }
    // Move original controls, not copies: listeners and saved settings survive.
    const quoteTools=bar.querySelector("#fyToolbar");
    for(const n of quoteTools?.querySelectorAll("[data-tm-menu-action]")||[])menuBody.append(n);
    const layoutTools=bar.querySelector(".sg-layout-tools");
    if(layoutTools)menuBody.append(layoutTools);
    menuBody.append(tools);
    bar.append(menu,done,...breaks);bar.classList.add("tm-top-customized");apply();
    styleButton.onclick=()=>{if(gesture)finish(true);state.style=state.style==="apple"?"freeform":"apple";apply();save();menu.open=false;};
    done.onclick=()=>setEdit(false);
    function setEdit(v){
      if(gesture)finish(true);
      editing=v;bar.classList.toggle("tm-top-editing",v);done.hidden=!v;menu.open=false;
      toggle.textContent=v?"Done · save top bar":"Customize top bar";toggle.setAttribute("aria-pressed",String(v));reset.hidden=!v;
      for(const p of panels.values())p.edit.hidden=!v;
      if(v)notice.textContent="Drag ⠿ · resize ↔ ↕ ↘ · A− / A+";else save();
    }
    toggle.onclick=()=>setEdit(!editing);
    reset.onclick=()=>{if(!window.confirm("Reset top bar order, size and text only? Your other layouts and trading records stay unchanged."))return;finish(true);state=normalize(null);apply();save();};
    mobile.addEventListener("change",()=>{finish(true);apply();});
    window.addEventListener("storage",e=>{if(!storageKey||e.key!==storageKey||gesture)return;try{state=normalize(JSON.parse(e.newValue||"null"));apply();notice.textContent="Top bar synced";}catch(_){}});
  }
  if(typeof module!=="undefined"&&module.exports)module.exports={normalize,dims,move,resize};
  else document.addEventListener("DOMContentLoaded",mount);
})();
