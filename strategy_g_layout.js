/* Layout only. Move existing nodes, never clone or replace trading controls. */
(()=>{
  "use strict";
  const KEY="SectorRS.threeGemsLayout.v1";
  const IDS=["gems","breadth","holding","ranking","stocks"];
  const WIDTH={gems:12,breadth:4,holding:4,ranking:4,stocks:12};
  const LABEL={gems:"Three Gems",breadth:"Market Breadth",holding:"Sector RS Holding Up",ranking:"Average RS Rank by Sector",stocks:"Sector stock details"};
  const clamp=(v,min,max)=>Math.max(min,Math.min(max,v));
  function gemSize(raw){
    return {w:Number.isFinite(raw?.w)?clamp(Math.round(raw.w*10)/10,15,100):null,
      h:Number.isFinite(raw?.h)?clamp(Math.round(raw.h),180,1400):null,
      mw:Number.isFinite(raw?.mw)?clamp(Math.round(raw.mw*10)/10,15,100):null,
      mh:Number.isFinite(raw?.mh)?clamp(Math.round(raw.mh),180,1400):null};
  }
  function gemResizeAt(before,start,dx,dy,axis,unit,compact){
    const result=gemSize(before),wk=compact?"mw":"w",hk=compact?"mh":"h";
    if(axis.includes("x"))result[wk]=clamp(Math.round((start.w+100*dx/Math.max(1,unit))*10)/10,15,100);
    if(axis.includes("y"))result[hk]=clamp(Math.round(start.h+dy),180,1400);
    return result;
  }
  function normalize(raw){
    const seen=new Set(),order=[];
    const input=Array.isArray(raw?.order)?raw.order:[];
    for(const id of [...input,...IDS])if(IDS.includes(id)&&!seen.has(id)){seen.add(id);order.push(id);}
    const sizes={};
    for(const id of IDS){
      const v=raw?.sizes?.[id];
      sizes[id]={w:Number.isFinite(v?.w)?clamp(Math.round(v.w),3,12):WIDTH[id],h:Number.isFinite(v?.h)?clamp(Math.round(v.h),200,1800):null,mh:Number.isFinite(v?.mh)?clamp(Math.round(v.mh),200,1800):null};
    }
    return {version:1,order,sizes,gems:Array.from({length:3},(_,i)=>gemSize(raw?.gems?.[i]))};
  }
  function move(order,id,target){
    if(!order.includes(id)||!order.includes(target)||id===target)return [...order];
    const result=order.filter(x=>x!==id);
    result.splice(order.indexOf(target),0,id);return result;
  }
  function sizeAt(start,dx,dy,unit,mobile){
    return {w:mobile?start.w:clamp(Math.round(start.w+dx/Math.max(1,unit)),3,12),h:clamp(Math.round(start.h+dy),200,1800)};
  }
  function mount(){
    const host=document.querySelector(".sg-workspace"),bar=document.querySelector(".top-bar");
    if(!host||!bar)return;
    const nodes={
      gems:document.getElementById("sgTradeColumn"),
      breadth:document.getElementById("breadthBar"),
      holding:document.getElementById("holdSecBody")?.closest(".mini-card"),
      ranking:document.getElementById("sectorList")?.closest(".card"),
      stocks:document.getElementById("stockBody")?.closest(".card")
    };
    if(IDS.some(id=>!nodes[id]))return;
    let state=normalize(null),savedOK=true,editing=false,gesture=null,gemGesture=null,gemGrid=null,gemObserver=null;
    const pref=window.trinityLedger?.preferenceKey;
    let storageKey=pref?null:KEY;
    if(pref)window.addEventListener("trinityPreferences",()=>{
      storageKey=pref(KEY);
      try{state=normalize(JSON.parse(localStorage.getItem(storageKey)||"null"));apply();}catch{}
    },{once:true});
    if(!pref)try{state=normalize(JSON.parse(localStorage.getItem(KEY)||"null"));}catch(_){savedOK=false;}
    const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined)n.textContent=txt;return n;};
    const button=(txt,label)=>{const n=el("button","",txt);n.type="button";n.title=label;n.setAttribute("aria-label",label);return n;};
    const controls=el("div","sg-layout-tools"),toggle=button("Arrange layout","Toggle dashboard layout editing"),reset=button("Reset layout","Restore default panel sizes and order");
    toggle.setAttribute("aria-pressed","false");
    const notice=el("span","sg-layout-notice",savedOK?"":"Layout storage unavailable");
    notice.setAttribute("role","status");controls.append(toggle,reset,notice);bar.append(controls);
    reset.hidden=true;
    const panels=new Map(),mobileView=window.matchMedia("(max-width: 850px)");
    function announce(msg){notice.textContent=msg;}
    function save(){
      try{if(!storageKey)return;localStorage.setItem(storageKey,JSON.stringify(state));savedOK=true;announce(editing?"Layout saved automatically":"Layout saved");}
      catch(_){savedOK=false;announce("Browser storage unavailable · session only");}
    }
    function applySize(id){
      const panel=panels.get(id),v=state.sizes[id];
      panel.style.setProperty("--sg-panel-span",String(v.w));
      const height=mobileView.matches?v.mh:v.h;
      panel.classList.toggle("sg-fixed-height",height!==null);
      if(height===null)panel.style.removeProperty("--sg-panel-height");else panel.style.setProperty("--sg-panel-height",height+"px");
      panel.querySelector(".sg-layout-dim").textContent=(mobileView.matches?"Full width":v.w+"/12")+" · "+(height===null?"Auto height":height+" px");
    }
    function apply(){
      for(const id of state.order){const panel=panels.get(id);host.append(panel);applySize(id);}
      for(const id of IDS){
        const panel=panels.get(id),i=state.order.indexOf(id);
        panel.querySelector("[data-shift='-1']").disabled=i===0;
        panel.querySelector("[data-shift='1']").disabled=i===state.order.length-1;
      }
      applyGemSizes();
    }
    function changeOrder(id,target){
      state.order=move(state.order,id,target);apply();save();
    }
    function setEdit(v){
      if(gesture)finishGesture(true);
      if(gemGesture)finishGem(true);
      editing=v;host.classList.toggle("sg-edit-layout",v);
      toggle.textContent=v?"Done · lock layout":"Arrange layout";
      toggle.setAttribute("aria-pressed",String(v));reset.hidden=!v;
      for(const panel of panels.values())panel.querySelector(".sg-layout-hdr").hidden=!v;
      applyGemSizes();
      announce(v?"Drag panels or resize each Gem using ↔ ↕ ↘":savedOK?"Layout saved":"Layout not saved");
    }
    function clearDrop(){
      for(const panel of panels.values())panel.classList.remove("sg-drop-target","sg-drag-source");
    }
    function finishGesture(cancel=false){
      if(!gesture)return;
      const g=gesture;gesture=null;clearDrop();
      if(g.type==="move"){if(!cancel&&g.target)changeOrder(g.id,g.target);}
      else if(cancel){state.sizes[g.id]=g.before;applySize(g.id);}
      else save();
    }
    function start(e,id,type){
      if(!editing||gesture||gemGesture||e.button!==0)return;
      const panel=panels.get(id),rect=panel.getBoundingClientRect(),hostRect=host.getBoundingClientRect();
      const handle=e.currentTarget;handle.setPointerCapture(e.pointerId);
      const gap=parseFloat(getComputedStyle(host).columnGap)||0;
      const mobile=window.matchMedia("(max-width: 850px)").matches;
      gesture={id,type,pointerId:e.pointerId,x:e.clientX,y:e.clientY,before:{...state.sizes[id]},start:{w:state.sizes[id].w,h:rect.height},unit:(hostRect.width+gap)/12,mobile,target:null};
      panel.classList.add("sg-drag-source");e.preventDefault();
    }
    function track(e){
      const g=gesture;if(!g||g.pointerId!==e.pointerId)return;
      if(g.type==="resize"){
        const v=sizeAt(g.start,e.clientX-g.x,e.clientY-g.y,g.unit,g.mobile);
        state.sizes[g.id]=g.mobile?{...g.before,mh:v.h}:{...g.before,w:v.w,h:v.h};applySize(g.id);
      }else{
        const hit=document.elementFromPoint(e.clientX,e.clientY)?.closest("[data-sg-layout-panel]");
        g.target=hit&&hit.dataset.sgLayoutPanel!==g.id?hit.dataset.sgLayoutPanel:null;
        for(const [id,panel] of panels)panel.classList.toggle("sg-drop-target",id===g.target);
      }
    }
    function wire(handle,id,type){
      handle.addEventListener("pointerdown",e=>start(e,id,type));
      handle.addEventListener("pointermove",track);
      handle.addEventListener("pointerup",e=>{if(gesture?.pointerId===e.pointerId)finishGesture();});
      handle.addEventListener("pointercancel",e=>{if(gesture?.pointerId===e.pointerId)finishGesture(true);});
      handle.addEventListener("lostpointercapture",e=>{if(gesture?.pointerId===e.pointerId)finishGesture(true);});
    }
    function compactGems(){return mobileView.matches||(gemGrid?.clientWidth||0)<710;}
    function applyGemSizes(){
      if(!gemGrid)return;
      const compact=compactGems();
      gemGrid.classList.toggle("sg-gem-compact",compact);
      [...gemGrid.children].filter(n=>n.classList.contains("sg-card")).forEach((card,i)=>{
        const v=state.gems[i];if(!v)return;
        const width=compact?v.mw:v.w,height=compact?v.mh:v.h;
        const basis=(width??(compact?100:100/3))/100;
        card.style.setProperty("--sg-gem-fraction",String(basis));
        card.classList.toggle("sg-gem-fixed",height!==null);
        if(height===null)card.style.removeProperty("--sg-gem-height");else card.style.setProperty("--sg-gem-height",height+"px");
        const tools=card.querySelector(".sg-gem-layout-tools");if(tools)tools.hidden=!editing;
        const dim=card.querySelector(".sg-gem-dim");if(dim)dim.textContent=(width===null?"Auto W":width.toFixed(1)+"%")+" · "+(height===null?"Auto H":height+"px");
      });
    }
    function finishGem(cancel=false){
      if(!gemGesture)return;
      const g=gemGesture;gemGesture=null;g.card.classList.remove("sg-gem-resizing");
      if(cancel){state.gems[g.i]=g.before;applyGemSizes();}else save();
    }
    function wireGem(handle,card,i,axis){
      handle.addEventListener("pointerdown",e=>{
        if(!editing||gesture||gemGesture||e.button!==0)return;
        const rect=card.getBoundingClientRect(),gap=parseFloat(getComputedStyle(gemGrid).columnGap)||0;
        const unit=gemGrid.clientWidth+gap;
        gemGesture={i,card,axis,pointerId:e.pointerId,x:e.clientX,y:e.clientY,unit,compact:compactGems(),before:{...state.gems[i]},start:{w:100*(rect.width+gap)/Math.max(1,unit),h:rect.height}};
        handle.setPointerCapture(e.pointerId);card.classList.add("sg-gem-resizing");e.preventDefault();e.stopPropagation();
      });
      handle.addEventListener("pointermove",e=>{
        const g=gemGesture;if(!g||g.pointerId!==e.pointerId)return;
        state.gems[i]=gemResizeAt(g.before,g.start,e.clientX-g.x,e.clientY-g.y,g.axis,g.unit,g.compact);applyGemSizes();e.preventDefault();
      });
      for(const [event,cancel] of [["pointerup",false],["pointercancel",true],["lostpointercapture",true]]){
        handle.addEventListener(event,e=>{if(gemGesture?.pointerId===e.pointerId)finishGem(cancel);});
      }
      handle.addEventListener("click",e=>e.stopPropagation());
      handle.addEventListener("keydown",e=>{
        if(!editing||!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(e.key))return;
        const dx=e.key==="ArrowLeft"?-10:e.key==="ArrowRight"?10:0,dy=e.key==="ArrowUp"?-20:e.key==="ArrowDown"?20:0;
        if((dx&&!axis.includes("x"))||(dy&&!axis.includes("y")))return;
        e.preventDefault();e.stopPropagation();
        const gap=parseFloat(getComputedStyle(gemGrid).columnGap)||0,unit=gemGrid.clientWidth+gap,rect=card.getBoundingClientRect();
        state.gems[i]=gemResizeAt(state.gems[i],{w:100*(rect.width+gap)/Math.max(1,unit),h:rect.height},dx,dy,dx?"x":"y",unit,compactGems());applyGemSizes();save();
      });
    }
    function mountGemControls(){
      if(gemGesture)finishGem(true);
      const next=document.querySelector("#strategyGPanel .sg-grid");
      if(!next)return;
      if(next!==gemGrid){
        gemObserver?.disconnect();gemGrid=next;gemGrid.classList.add("sg-gem-custom-grid");
        [...gemGrid.children].filter(n=>n.classList.contains("sg-card")).forEach((card,i)=>{
          if(card.querySelector(":scope > .sg-gem-body"))return;
          const body=el("div","sg-gem-body");body.append(...card.childNodes);
          const tools=el("div","sg-gem-layout-tools");tools.hidden=!editing;
          tools.addEventListener("click",e=>e.stopPropagation());
          const dim=el("span","sg-gem-dim"),resetGem=button("Reset","Reset Gem "+(i+1)+" width and height");
          resetGem.onclick=e=>{e.stopPropagation();const v=state.gems[i];if(compactGems()){v.mw=null;v.mh=null;}else{v.w=null;v.h=null;}applyGemSizes();save();};
          tools.append(dim,resetGem);
          for(const [axis,label,title] of [["x","↔","Drag horizontally to resize width"],["y","↕","Drag vertically to resize height"],["xy","↘","Drag to resize both axes"]]){
            const handle=button(label,title+" of Gem "+(i+1));handle.className="sg-gem-handle sg-gem-handle-"+axis;tools.append(handle);wireGem(handle,card,i,axis);
          }
          card.append(body,tools);
        });
        if(typeof ResizeObserver!=="undefined"){gemObserver=new ResizeObserver(()=>{if(!gemGesture)applyGemSizes();});gemObserver.observe(gemGrid);}
      }
      applyGemSizes();
    }
    document.addEventListener("sectorrs:strategy-g-rendered",mountGemControls);
    for(const id of IDS){
      const panel=el("section","sg-layout-panel");panel.dataset.sgLayoutPanel=id;
      const header=el("div","sg-layout-hdr");header.hidden=true;
      const drag=button("⠿ "+LABEL[id],"Drag to reorder "+LABEL[id]);drag.className="sg-layout-drag";
      const dim=el("span","sg-layout-dim"),up=button("↑","Move "+LABEL[id]+" earlier"),down=button("↓","Move "+LABEL[id]+" later");
      up.dataset.shift="-1";down.dataset.shift="1";
      for(const [b,delta] of [[up,-1],[down,1]])b.onclick=()=>{const target=state.order[state.order.indexOf(id)+delta];if(target)changeOrder(id,target);};
      const narrow=button("−","Narrow "+LABEL[id]),wide=button("+","Widen "+LABEL[id]),auto=button("Auto H","Restore automatic height for "+LABEL[id]);
      narrow.className=wide.className="sg-layout-width";
      for(const [b,delta] of [[narrow,-1],[wide,1]])b.onclick=()=>{state.sizes[id].w=clamp(state.sizes[id].w+delta,3,12);applySize(id);save();};
      auto.onclick=()=>{state.sizes[id][mobileView.matches?"mh":"h"]=null;applySize(id);save();};
      header.append(drag,dim,up,down,narrow,wide,auto);
      const content=el("div","sg-layout-content");content.append(nodes[id]);
      const resize=button("◢","Drag to resize "+LABEL[id]);resize.className="sg-layout-resize";
      resize.addEventListener("keydown",e=>{
        if(!editing||!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(e.key))return;
        e.preventDefault();const v=state.sizes[id];
        if(e.key==="ArrowLeft"||e.key==="ArrowRight"){if(mobileView.matches)return;v.w=clamp(v.w+(e.key==="ArrowRight"?1:-1),3,12);}
        else {const key=mobileView.matches?"mh":"h";v[key]=clamp((v[key]??panel.getBoundingClientRect().height)+(e.key==="ArrowDown"?40:-40),200,1800);}
        applySize(id);save();
      });
      panel.append(header,content,resize);panels.set(id,panel);wire(drag,id,"move");wire(resize,id,"resize");
    }
    // Preserve all legacy hidden nodes and their handlers; only the five
    // visible panels move to the new grid.
    for(const old of [...host.children])old.classList.add("sg-layout-legacy");
    host.classList.add("sg-custom-layout");apply();mountGemControls();
    mobileView.addEventListener("change",()=>{if(gesture)finishGesture(true);if(gemGesture)finishGem(true);for(const id of IDS)applySize(id);applyGemSizes();});
    toggle.onclick=()=>setEdit(!editing);
    reset.onclick=()=>{if(!window.confirm("Reset panel order and sizes only? Your holdings and strategy settings will remain unchanged."))return;state=normalize(null);apply();save();};
    window.addEventListener("storage",e=>{if(!storageKey||e.key!==storageKey||gesture||gemGesture)return;try{state=normalize(JSON.parse(e.newValue||"null"));apply();announce("Layout synced in this browser");}catch(_){}});
  }
  if(typeof module!=="undefined"&&module.exports)module.exports={normalize,move,sizeAt,gemSize,gemResizeAt};
  else document.addEventListener("DOMContentLoaded",mount);
})();
