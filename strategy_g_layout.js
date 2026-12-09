/* Layout only. Move existing nodes, never clone or replace trading controls. */
(()=>{
  "use strict";
  const KEY="SectorRS.threeGemsLayout.v1";
  const IDS=["gems","breadth","holding","ranking","stocks"];
  const WIDTH={gems:12,breadth:4,holding:4,ranking:4,stocks:12};
  const LABEL={gems:"Three Gems",breadth:"Market Breadth",holding:"Sector RS Holding Up",ranking:"Average RS Rank by Sector",stocks:"Sector stock details"};
  const clamp=(v,min,max)=>Math.max(min,Math.min(max,v));
  function normalize(raw){
    const seen=new Set(),order=[];
    const input=Array.isArray(raw?.order)?raw.order:[];
    for(const id of [...input,...IDS])if(IDS.includes(id)&&!seen.has(id)){seen.add(id);order.push(id);}
    const sizes={};
    for(const id of IDS){
      const v=raw?.sizes?.[id];
      sizes[id]={w:Number.isFinite(v?.w)?clamp(Math.round(v.w),3,12):WIDTH[id],h:Number.isFinite(v?.h)?clamp(Math.round(v.h),200,1800):null,mh:Number.isFinite(v?.mh)?clamp(Math.round(v.mh),200,1800):null};
    }
    return {version:1,order,sizes};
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
    let state=normalize(null),savedOK=true,editing=false,gesture=null;
    try{state=normalize(JSON.parse(localStorage.getItem(KEY)||"null"));}catch(_){savedOK=false;}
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
      try{localStorage.setItem(KEY,JSON.stringify(state));savedOK=true;announce(editing?"Layout saved automatically":"Layout saved");}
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
    }
    function changeOrder(id,target){
      state.order=move(state.order,id,target);apply();save();
    }
    function setEdit(v){
      if(gesture)finishGesture(true);
      editing=v;host.classList.toggle("sg-edit-layout",v);
      toggle.textContent=v?"Done · lock layout":"Arrange layout";
      toggle.setAttribute("aria-pressed",String(v));reset.hidden=!v;
      for(const panel of panels.values())panel.querySelector(".sg-layout-hdr").hidden=!v;
      announce(v?"Drag handles to move · drag corner to resize":savedOK?"Layout saved":"Layout not saved");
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
      if(!editing||gesture||e.button!==0)return;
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
    host.classList.add("sg-custom-layout");apply();
    mobileView.addEventListener("change",()=>{if(gesture)finishGesture(true);for(const id of IDS)applySize(id);});
    toggle.onclick=()=>setEdit(!editing);
    reset.onclick=()=>{if(!window.confirm("Reset panel order and sizes only? Your holdings and strategy settings will remain unchanged."))return;state=normalize(null);apply();save();};
    window.addEventListener("storage",e=>{if(e.key!==KEY||gesture)return;try{state=normalize(JSON.parse(e.newValue||"null"));apply();announce("Layout synced in this browser");}catch(_){}});
  }
  if(typeof module!=="undefined"&&module.exports)module.exports={normalize,move,sizeAt};
  else document.addEventListener("DOMContentLoaded",mount);
})();
