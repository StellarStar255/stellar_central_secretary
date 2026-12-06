/* A preview is mandatory; no cleanup target is selected automatically. */
(()=>{
 let api,dialog,confirmation,plan,pendingCleanup,busy=false;const t=s=>StellarI18n.t(s),names={originals:'原件',backups:'本机备份',deleted_attachments:'已删附件恢复副本',uploads:'上传暂存',working_files:'编辑工作文件',video_cache:'视频缓存',database:'数据库',other:'其他本机文件'};
 const field=selector=>dialog.querySelector(selector);
 const cacheKey='stellar.storage-usage';
 const cacheLifetime=86400;
 // Browser clocks can be rounded even for a scan from the same machine.
 const clockTolerance=2;
 let library='',lastScan=0,scannedRevision,retryAfter=0,pendingFolder='',dialogLanguage;
 function size(bytes){
  const units=['B','KB','MB','GB','TB'];
  let unit=0;
  while(bytes>=1000&&unit<units.length-1){bytes/=1000;unit++}
  return new Intl.NumberFormat(StellarI18n.locale,{maximumFractionDigits:2}).format(bytes)+' '+units[unit];
 }
 function showTotal(data){
  lastScan=data.scanned_at;
  scannedRevision=data.revision;
  retryAfter=0;
  document.querySelector('#sidebar-storage-size').textContent=size(data.total_bytes);
 }
 function readCache(raw){
  try{
   const cached=JSON.parse(raw);
   if(cached?.library===library&&Number.isSafeInteger(cached.total_bytes)&&cached.total_bytes>=0&&
      Number.isFinite(cached.scanned_at)&&cached.scanned_at>lastScan&&cached.scanned_at<=Date.now()/1000+clockTolerance)showTotal(cached);
  }catch{}
 }
 function remember(data){
  if(data.scanned_at<lastScan&&lastScan<=Date.now()/1000+clockTolerance)return;
  showTotal(data);
  if(library)try{localStorage.setItem(cacheKey,JSON.stringify({library,total_bytes:data.total_bytes,scanned_at:lastScan,revision:scannedRevision}))}catch{}
 }
 async function syncLibrary(folder,revision){
  if(!folder)return;
  const now=Date.now()/1000;
  const label=document.querySelector('#sidebar-storage-size');
  if(folder!==library){
   library=folder;
   retryAfter=lastScan=0;
   scannedRevision=undefined;
   label.textContent='…';
   try{readCache(localStorage.getItem(cacheKey))}catch{}
  }
  const fresh=scannedRevision===revision&&now-lastScan<cacheLifetime&&lastScan<=now+clockTolerance;
  if(pendingFolder===folder||now<retryAfter||fresh)return;
  pendingFolder=folder;
  const before=lastScan;
  try{
   const data=await api('/api/storage/overview',{});
   if(folder===library&&lastScan===before)remember(data);
  }catch{
   if(folder===library&&lastScan===before){
    if(!lastScan)label.textContent='—';
    retryAfter=Date.now()/1000+60;
   }
  }finally{if(pendingFolder===folder)pendingFolder=''}
 }
 function create(){
  if(dialog&&dialogLanguage===StellarI18n.language)return;
  dialog?.remove();
  confirmation?.remove();
  dialogLanguage=StellarI18n.language;
  dialog=document.createElement('dialog');
  dialog.id='storage-dialog';
  dialog.setAttribute('aria-labelledby','storage-title');
  dialog.innerHTML=`<form method="dialog" class="dialog-head"><h2 id="storage-title">${t('存储空间与清理')}</h2><button type="submit" class="icon-button" aria-label="${t('关闭')}">×</button></form>
   <p class="muted">${t('先选择明细再清理。原件、数据库和编辑工作文件不会列为清理对象；每个备份目录至少保留最新一份备份。')}</p>
   <strong data-storage-total></strong><div data-storage-overview></div><p role="status" data-storage-status></p>
   <button type="button" class="secondary" data-storage-select-all aria-controls="storage-candidates" hidden>${t('全选')}</button>
   <div id="storage-candidates" data-storage-items></div><p data-storage-selected></p>
   <button type="button" class="secondary" data-storage-refresh>${t('重新扫描')}</button>
   <button type="button" class="secondary" data-storage-clean disabled>${t('清理所选项目')}</button>
   <p role="status" data-storage-result hidden></p>`;
  confirmation=document.createElement('dialog');
  confirmation.id='storage-confirm-dialog';
  confirmation.setAttribute('aria-labelledby','storage-confirm-title');
  confirmation.setAttribute('aria-describedby','storage-confirm-details');
  confirmation.innerHTML=`<h2 id="storage-confirm-title">${t('确认清理')}</h2>
   <p data-storage-confirm-selection></p>
   <p id="storage-confirm-details">${t('所选项目将被永久移除。')}</p>
   <form method="dialog">
    <button class="secondary" value="cancel" autofocus>${t('取消')}</button>
    <button class="danger-button" value="clean">${t('确认清理')}</button>
   </form>`;
  document.body.append(dialog,confirmation);
  confirmation.addEventListener('close',()=>{
   const request=pendingCleanup;
   pendingCleanup=null;
   if(confirmation.returnValue==='clean'&&request&&dialog.open)void clean(request);
  });
  field('[data-storage-refresh]').onclick=load;
  field('[data-storage-clean]').onclick=confirmCleanup;
  field('[data-storage-items]').onchange=selection;
  field('[data-storage-select-all]').onclick=()=>{
   const boxes=dialog.querySelectorAll('[data-storage-id]');
   const checked=Array.from(boxes).some(box=>!box.checked);
   for(const box of boxes)box.checked=checked;
   selection();
  };
 }
 function overview(data){
  remember(data);
  field('[data-storage-total]').textContent=t('知识库与备份')+' · '+size(data.total_bytes);
  const target=field('[data-storage-overview]');
  target.replaceChildren();
  for(const [key,value] of Object.entries(data.groups)){
   const row=document.createElement('p');
   row.textContent=t(names[key])+' · '+size(value.bytes)+' · '+value.files;
   target.append(row);
  }
 }
 function selection(){
  const boxes=dialog.querySelectorAll('[data-storage-id]'),ids=new Set();
  for(const box of boxes){
   box.disabled=busy;
   if(box.checked)ids.add(box.dataset.storageId);
  }
  const bytes=plan?.items.reduce((sum,item)=>sum+(ids.has(item.id)?item.bytes:0),0)||0;
  field('[data-storage-selected]').textContent=t('已选项目：')+ids.size+' · '+size(bytes);
  const selectAll=field('[data-storage-select-all]');
  selectAll.hidden=!boxes.length;
  selectAll.disabled=busy;
  selectAll.textContent=t(boxes.length&&ids.size===boxes.length?'取消全选':'全选');
  field('[data-storage-clean]').disabled=busy||!ids.size;
  field('[data-storage-refresh]').disabled=busy;
  return [...ids];
 }
 async function scan(){
  plan=null;
  field('[data-storage-items]').replaceChildren();
  selection();
  field('[data-storage-status]').textContent=t('正在扫描存储空间…');
  plan=await api('/api/storage/preview',{});
  const target=field('[data-storage-items]');
  overview(plan.overview);
  for(const item of plan.items){
   const label=document.createElement('label'),box=document.createElement('input');
   label.className='check';
   box.type='checkbox';
   box.dataset.storageId=item.id;
   label.append(box,document.createTextNode(t(names[item.kind])+' · '+item.name+' · '+size(item.bytes)));
   if(item.backup_folder){
    const row=document.createElement('div'),details=document.createElement('details');
    const summary=document.createElement('summary'),path=document.createElement('span');
    summary.textContent=t(item.current_folder?'当前备份目录':'旧备份目录');
    path.textContent=item.backup_folder;
    details.className='cleanup-backup-location';
    details.append(summary,path);
    box.setAttribute('aria-label',label.textContent+' · '+summary.textContent+' · '+item.backup_folder);
    row.append(label,details);
    target.append(row);
   }else target.append(label);
  }
  field('[data-storage-status]').textContent=t(plan.items.length?'预览有效期 10 分钟；清理恢复副本后将无法撤销该附件删除。':'没有可清理的过期上传、恢复副本或旧备份。');
 }
 async function load(){
  if(busy)return;
  busy=true;
  field('[data-storage-result]').hidden=true;
  try{await scan()}
  catch(error){field('[data-storage-status]').textContent=error.message}
  finally{busy=false;selection()}
 }
 function confirmCleanup(){
  if(busy||!plan||pendingCleanup)return;
  const ids=selection();
  if(!ids.length)return;
  pendingCleanup={token:plan.token,ids,confirmed:true};
  confirmation.querySelector('[data-storage-confirm-selection]').textContent=field('[data-storage-selected]').textContent;
  confirmation.returnValue='';
  confirmation.showModal();
 }
 async function clean(request){
  busy=true;selection();
  const feedback=field('[data-storage-result]');
  feedback.hidden=false;
  feedback.textContent=t('正在清理所选项目…');
  try{
   const result=await api('/api/storage/clean',request);
   overview(result.overview);
   feedback.textContent=t('已清理项目：')+result.removed.length+(result.failed.length?' · '+t('部分文件被占用，未能清理：')+result.failed.join(', '):'');
   try{await scan()}
   catch(error){field('[data-storage-status]').textContent=error.message}
  }catch(error){feedback.textContent=error.message}
  finally{busy=false;selection()}
 }
 function open(){create();dialog.showModal();void load()}
 globalThis.StellarStorage={syncLibrary,bind(options){
  ({api}=options);
  document.querySelector('#storage-open').onclick=open;
  document.querySelector('#sidebar-storage').onclick=open;
  window.addEventListener('storage',event=>{
   if(event.key===cacheKey&&event.storageArea===localStorage)readCache(event.newValue);
  });
 }};
})();
