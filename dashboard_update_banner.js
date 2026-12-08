/* Display last launcher check; direct file opening cannot start Python. */
document.addEventListener('DOMContentLoaded',()=>{
 const bar=document.querySelector('.top-bar');if(!bar)return;
 const s=window.DASHBOARD_UPDATE_STATUS,meta=window.RS_DATA?.price_meta,refresh=meta?.refresh,journal=window.RECOMMENDATION_JOURNAL;
 const d=document.createElement('div');d.id='dashboardUpdateBanner';
 d.style.cssText='margin:0 0 12px;padding:10px 13px;border-radius:8px;border:1px solid #30363d;background:#161b22;font-size:12px;line-height:1.5;';
 const fresh=s?.state==='CURRENT'&&s.target===meta?.latest_cache_date&&journal?.dataFreshness?.verified;
 const title=document.createElement('strong');title.style.color=fresh?'#7ee787':'#eab308';
 title.textContent=fresh?'LAST LAUNCH CHECK PASSED':'DATA UPDATE NOT VERIFIED';
 const detail=document.createElement('div');
 detail.textContent=(s?.message||'Open via Open SectorRS.cmd to automatically check and refresh data. Direct HTML opening only reads saved files.')+' · Cached session '+(meta?.latest_cache_date||'unknown')+(s?.checkedAt?' · Checked '+s.checkedAt:'')+(refresh?.latest_date_count!=null?' · Cached refresh '+refresh.latest_date_count+'/'+refresh.requested:'');
 const note=document.createElement('div');note.className='sub';note.textContent='Completed daily NSE bars, not streaming quotes. Use the desktop launcher for every new session; this page does not execute local Python.';
 d.append(title,detail,note);bar.after(d);
});