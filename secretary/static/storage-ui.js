/* A preview is mandatory; no cleanup target is selected automatically. */
(()=>{
 let api,bindBackdropDismiss,dialog,confirmation,plan,pendingCleanup,busy=false;const t=s=>StellarI18n.t(s),names={originals:'原件',backups:'本机备份',deleted_attachments:'已删附件恢复副本',uploads:'上传暂存',working_files:'编辑工作文件',video_cache:'视频缓存',database:'数据库',browser_data:'浏览器资料',browser_offline:'网站离线缓存',browser_packages:'组件安装缓存',browser_models:'浏览器模型',browser_cache:'浏览器缓存',unchanged:'未修改的副本（30 天以上）',other:'其他本机文件'};
 const field=selector=>dialog.querySelector(selector);
 const cacheKey='stellar.storage-usage';
 const cacheLifetime=300;
 const folderTitle=(kind,name)=>names['browser_'+kind]?t(names['browser_'+kind])+' · '+name:name;
 const profileTitle=name=>name==='browser-live-profile'?'ChatGPT':t('网页读取');
 function node(tag,text,cls){
  const result=document.createElement(tag);
  if(text!=null)result.textContent=text;
  if(cls)result.className=cls;
  return result;
 }
 function action(text,run){
  const button=node('button',text,'secondary');
  button.type='button';button.onclick=run;
  return button;
 }
 function breakdown(title,rows){
  const details=node('details');
  details.append(node('summary',title+' · '+rows.length));
  const list=node('div',null,'profile-list');
  for(const [name,bytes] of rows){
   const row=node('div',null,'profile-line');
   row.append(node('bdi',name),node('span',size(bytes)));
   list.append(row);
  }
  details.append(list);
  return details;
 }
 function browserDetails(data){
  const section=field('[data-browser-storage]');
  section.replaceChildren();
  const amount=data.groups.browser_data.bytes+data.groups.browser_cache.bytes;
  section.append(node('summary',t('专用浏览器空间')+' · '+size(amount)));
  section.append(node('p',t('专用浏览器占用不计入知识库与备份。'),'muted'));
  section.open=Boolean(data.warning)||section.open;
  if(data.warning){
   const reason=amount>=data.warning_bytes?size(amount)+' ≥ '+size(data.warning_bytes):'+'+size(data.browserGrowth);
   section.append(node('p','⚠ '+t('浏览器占用较大，请查看明细。')+' '+reason,'profile-alert'));
  }
  const form=node('div',null,'profile-line');
  const limit=node('select');
  limit.id='browser-cache-limit';
  for(const value of [0,64,128,256,512,1024]){
   limit.add(new Option(value?value+' MiB':t('关闭'),value,false,value===plan.cache_limit));
  }
  const offlineLimit=limit.cloneNode(true);
  offlineLimit.id='browser-offline-limit';
  offlineLimit.value=String(plan.offline_limit??0);
  const offlineLabel=node('label',t('离线缓存自动清理上限'));
  offlineLabel.htmlFor=offlineLimit.id;
  const label=node('label',t('每个浏览器的缓存上限'));
  label.htmlFor=limit.id;
  const status=node('span');
  status.setAttribute('role','status');
  const save=action(t('保存设置'),async()=>{
   save.disabled=limit.disabled=offlineLimit.disabled=true;
   try{
    await api('/api/storage/browser-settings',{limit:Number(limit.value),offline_limit:Number(offlineLimit.value)});
    status.textContent=t('已保存');
   }catch(error){status.textContent=t(error.message)}
   finally{save.disabled=limit.disabled=offlineLimit.disabled=false}
  });
  offlineLimit.onchange=limit.onchange=()=>{status.textContent=''};
  const control=(label,select)=>{
   const pair=node('div',null,'profile-line');
   pair.append(label,select);
   return pair;
  };
  form.append(control(label,limit),control(offlineLabel,offlineLimit),save,status);
  section.append(form,node('p',t('启用后，超过上限会清空该浏览器的全部网站离线缓存，部分网站需重新联网。'),'muted'));
  section.append(node('p',t('启动时和每 6 小时检查，仅在浏览器关闭后清理超限缓存。'),'muted'));
  const cards=node('div',null,'profile-cards');
  for(const profile of plan.profiles){
   const card=node('section',null,'profile-card');
   const title=node('div',null,'profile-line');
   const available=plan.items.filter(item=>item.name===profile.profile&&item.kind.startsWith('browser_')).reduce((n,item)=>n+item.bytes,0);
   title.append(node('strong',profileTitle(profile.profile)),node('strong',size(profile.bytes)));
   card.append(title);
   if(profile.directories.length){
    const [kind,name,bytes]=profile.directories[0];
    card.append(node('p',folderTitle(kind,name)+' · '+size(bytes),'muted'));
   }
   const reasons={
    running:'请先关闭专用浏览器，再重新扫描。',
    locked:'检测到浏览器锁，可能是异常退出后残留。请重新打开并正常退出该浏览器，再扫描。',
    unknown:'无法核实浏览器状态，请检查 Chrome 和进程访问权限后重新扫描。',
    protected:'浏览器目录与备份目录重叠，已暂停清理。',
    capturing:'请先停止所有网页读取，再关闭专用浏览器。'
   };
   card.dataset.state=profile.state;
   if(profile.idle)card.append(node('p',t('可清理空间')+' · '+size(available)));
   card.append(breakdown(t('目录占用'),profile.directories.map(([kind,name,bytes])=>[folderTitle(kind,name),bytes])));
   if(profile.sites.length)card.append(breakdown(t('可识别的网站（已计入目录）'),profile.sites));
   const offline=plan.items.find(item=>item.name===profile.profile&&item.kind==='browser_offline');
   const bytes=profile.directories.find(([kind])=>kind==='offline')?.[2]||0;
   const clear=action(t('清理网站离线缓存')+' · '+size(bytes),()=>{
     if(busy||pendingCleanup||!plan?.items.includes(offline))return;
     showConfirmation([offline.id],profileTitle(profile.profile)+' · '+t('网站离线缓存')+' · '+size(offline.bytes),
      t('离线内容将永久移除，部分网站可能需要重新联网。保留 Cookie 和其他网站数据库。'));
    });
   clear.dataset.offlineProfile=profile.profile;
   clear.disabled=!offline;
   const controls=node('div',null,'offline-actions');
   if(!offline){
    const reason=profile.idle?(bytes?'文件已变化，请重新预览清理内容':'没有网站离线缓存。'):reasons[profile.state]||reasons.unknown;
    const hint=node('p',t(reason),'muted');
    hint.id='offline-hint-'+profile.profile;
    clear.title=hint.textContent;
    clear.setAttribute('aria-describedby',hint.id);
    controls.append(hint);
    if(!profile.idle||bytes){
     const close=profile.state==='running';
     const retry=action(t(close?'关闭并重新扫描':'重新扫描'),()=>close?askClose(profile):load());
     retry.dataset.retryProfile=profile.profile;
     controls.append(retry);
    }
   }
   controls.append(clear);
   card.append(controls);
   if(profile.resettable){
    const reset=action(t('重置此浏览器'),()=>askReset(profile));
    reset.dataset.resetProfile=profile.profile;
    card.append(reset);
   }
   cards.append(card);
  }
  section.append(cards);
  if(plan.items.some(item=>item.kind==='browser_models')){
   section.append(node('p',t('模型文件可重新下载，不会自动清理。'),'muted'));
  }
 }
 function askClose(profile){
  if(busy||pendingCleanup||!plan?.profiles.includes(profile))return;
  const title=t('关闭并重新扫描');
  showConfirmation([],profileTitle(profile.profile),t('将关闭此专用浏览器的所有标签页。请先保存工作，登录资料会保留。'),title,async()=>{
   busy=true;selection();
   const button=field('[data-retry-profile="'+profile.profile+'"]');
   button.disabled=true;
   button.setAttribute('aria-busy','true');
   button.textContent=t('正在处理…');
   try{await api('/api/storage/browser-close',{profile:profile.profile,confirmed:true})}
   catch(error){field('[data-storage-status]').textContent=error.message}
   try{
    await scan();
    const current=plan.profiles.find(p=>p.profile===profile.profile);
    if(current?.state==='running'){
     const card=field('[data-retry-profile="'+profile.profile+'"]').closest('.profile-card');
     card.append(node('p',t('未能自动关闭。请手动退出此专用浏览器后重新扫描。'),'profile-alert'));
    }
   }catch(error){field('[data-storage-status]').textContent=error.message}
   finally{busy=false;selection()}
  });
 }
 function askReset(profile){
  if(busy||!plan)return;
  const token=plan.token;
  const modal=node('dialog');
  modal.id='browser-reset-dialog';
  const title=node('h2',t('重置此浏览器')+' · '+profileTitle(profile.profile));
  title.id='browser-reset-title';modal.setAttribute('aria-labelledby',title.id);
  const label=node('label',t('输入 RESET 确认'));
  const input=node('input');input.autocomplete='off';input.spellcheck=false;
  label.append(input);
  const cancel=action(t('取消'),()=>modal.close());
  cancel.autofocus=true;
  const error=node('p');error.setAttribute('role','alert');
  const reset=action(t('重置此浏览器'),async()=>{
   if(busy||input.value!=='RESET'||token!==plan?.token)return;
   busy=true;selection();reset.disabled=cancel.disabled=input.disabled=true;
   error.textContent=t('正在处理…');
   try{
    await api('/api/storage/browser-reset',{token,profile:profile.profile,confirm_profile:profile.profile,confirmed:true});
    modal.close();
    field('[data-storage-result]').hidden=true;
    await scan();
    field('[data-storage-result]').textContent=profileTitle(profile.profile)+' · '+t('重置完成');
    field('[data-storage-result]').hidden=false;
   }catch(e){
    error.textContent=t(e.message);cancel.disabled=false;
    if(!modal.open)field('[data-storage-status]').textContent=error.textContent;
   }finally{busy=false;selection()}
  });
  reset.className='danger-button';reset.disabled=true;
  input.oninput=()=>{reset.disabled=input.value!=='RESET'};
  const actions=node('div',null,'profile-line');actions.append(cancel,reset);
  modal.append(title,node('p',size(profile.bytes)+' · '+t('将永久删除此专用浏览器的全部资料，包括登录、扩展和离线数据。需要重新登录。')),label,error,actions);
  modal.oncancel=e=>{if(cancel.disabled)e.preventDefault()};
  modal.onclose=()=>modal.remove();
  bindBackdropDismiss(modal,{checkCancel:true});
  document.body.append(modal);modal.showModal();
 }
 function history(data){
  const date=new Date(data.scanned_at*1000);
  const day=[date.getFullYear(),String(date.getMonth()+1).padStart(2,'0'),String(date.getDate()).padStart(2,'0')].join('-');
  const key='stellar.storage-history.'+library;
  try{
   const rows=JSON.parse(localStorage.getItem(key)||'[]').filter(row=>row.day<day).slice(-29);
   // Older records included both browser groups in the library total.
   for(const row of rows){
    if(row.scope==='library')continue;
    row.total-=(row.groups.browser_data||0)+(row.groups.browser_cache||0);
    row.scope='library';
   }
   rows.push({day,scope:'library',total:data.total_bytes,groups:Object.fromEntries(Object.entries(data.groups).map(([k,v])=>[k,v.bytes]))});
   localStorage.setItem(key,JSON.stringify(rows));
   return rows;
  }catch{return []}
 }
 function showHistory(rows){
  const panel=field('[data-storage-history]');
  panel.replaceChildren();
  const summary=document.createElement('summary');
  summary.textContent=t('空间变化（最近 30 个记录日）');
  panel.append(summary);
  const change=n=>(n>0?'+':'−')+size(Math.abs(n));
  for(let i=rows.length-1;i>=0;i--){
   const row=rows[i],before=rows[i-1],line=document.createElement('p');
   const parts=[row.day,size(row.total)];
   if(before){
    if(row.total!==before.total)parts.push(change(row.total-before.total));
    for(const [k,v] of Object.entries(row.groups)){
     const delta=v-before.groups[k];
     if(delta&&names[k]&&!k.startsWith('browser_'))parts.push(t(names[k])+' '+change(delta));
    }
   }
   line.textContent=parts.join(' · ');
   panel.append(line);
  }
  panel.hidden=!rows.length;
 }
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
  const button=document.querySelector('#sidebar-storage');
  button.toggleAttribute('data-warning',Boolean(data.warning));
  button.title=t(data.warning?'浏览器占用较大，请查看明细。':'查看最新空间占用和分类明细');
 }
 function readCache(raw){
  try{
   const cached=JSON.parse(raw);
   if(cached?.scope==='library'&&cached.library===library&&Number.isSafeInteger(cached.total_bytes)&&cached.total_bytes>=0&&
      Number.isFinite(cached.scanned_at)&&cached.scanned_at>lastScan&&cached.scanned_at<=Date.now()/1000+clockTolerance)showTotal(cached);
  }catch{}
 }
 function remember(data){
  if(data.scanned_at<lastScan&&lastScan<=Date.now()/1000+clockTolerance)return;
  if(library)data.history=history(data);
  const current=data.groups.browser_cache.bytes+data.groups.browser_data.bytes;
  const prior=data.history?.at(-2)?.groups;
  data.browserGrowth=prior?current-prior.browser_cache-prior.browser_data:0;
  data.warning=current>=data.warning_bytes||data.browserGrowth>=256000000;
  showTotal(data);
  if(library)try{localStorage.setItem(cacheKey,JSON.stringify({scope:'library',library,total_bytes:data.total_bytes,scanned_at:lastScan,revision:scannedRevision,warning:data.warning}))}catch{}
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
   <p class="muted">${t('仅清理勾选的项目。保留原件、数据库、已修改的编辑副本和每个目录的最新备份。')}</p>
   <strong data-storage-total></strong><div data-storage-overview></div><details data-browser-storage hidden></details><details data-storage-history hidden></details><details data-storage-legacy hidden></details><p role="status" data-storage-status></p>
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
  bindBackdropDismiss(dialog);
  bindBackdropDismiss(confirmation);
  document.body.append(dialog,confirmation);
  confirmation.addEventListener('close',()=>{
   const request=pendingCleanup;
   pendingCleanup=null;
   if(confirmation.returnValue==='clean'&&request&&dialog.open)void request();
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
  showHistory(data.history||[]);
  const target=field('[data-storage-overview]');
  target.replaceChildren();
  for(const [key,value] of Object.entries(data.groups)){
   const row=document.createElement('p');
   if(key.startsWith('browser_'))continue;
   row.textContent=t(names[key])+' · '+size(value.bytes)+' · '+value.files;
   target.append(row);
  }
 }
 function selection(){
  dialog.toggleAttribute('data-storage-busy',busy);
  for(const button of dialog.querySelectorAll('[data-offline-profile],[data-retry-profile],[data-reset-profile]')){
   const profile=button.dataset.offlineProfile;
   button.disabled=busy||button.hasAttribute('data-stale')||Boolean(profile&&!plan?.items.some(item=>item.kind==='browser_offline'&&item.name===profile));
  }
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
  field('[data-browser-storage]').hidden=true;
  field('[data-storage-items]').replaceChildren();
  selection();
  field('[data-storage-status]').textContent=t('正在扫描存储空间…');
  plan=await api('/api/storage/preview',{});
  const target=field('[data-storage-items]');
  overview(plan.overview);
  browserDetails(plan.overview);
  field('[data-browser-storage]').hidden=false;
  const legacy=field('[data-storage-legacy]');
  legacy.hidden=!plan.legacy?.length;
  const summary=document.createElement('summary');
  summary.textContent=t('来源知识库未知')+' · '+(plan.legacy?.length||0);
  legacy.replaceChildren(summary);
  for(const entry of plan.legacy||[]){
   const line=document.createElement('p'),verify=document.createElement('button');
   line.textContent=[new Date(entry.created).toLocaleString(),size(entry.size),entry.folder,entry.id].join(' · ')+' ';
   verify.type='button';verify.className='secondary';verify.textContent=t('验证此备份');
   verify.onclick=async()=>{
    verify.disabled=true;
    try{
     await api('/api/backups/verify',{id:entry.id,folder:entry.folder});
     verify.textContent=t('备份验证通过，当前资料未修改');
    }catch(error){verify.textContent=error.message}
    finally{verify.disabled=false}
   };
   line.append(verify);legacy.append(line);
  }
  for(const item of plan.items){
   if(item.kind==='browser_offline')continue;
   const label=document.createElement('label'),box=document.createElement('input');
   label.className='check';
   box.type='checkbox';
   box.dataset.storageId=item.id;
   label.append(box,document.createTextNode(t(names[item.kind])+' · '+(item.kind.startsWith('browser_')?profileTitle(item.name):item.name)+' · '+size(item.bytes)));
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
  field('[data-storage-status]').textContent=t(plan.items.length?'预览有效期 10 分钟；清理恢复副本后将无法撤销该附件删除。':'没有可清理的项目。');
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
  showConfirmation(ids,field('[data-storage-selected]').textContent,t('所选项目将被永久移除。'));
 }
 function showConfirmation(ids,summary,details,title=t('确认清理'),onConfirm=null){
  const request={token:plan.token,ids,confirmed:true};
  pendingCleanup=onConfirm||(()=>clean(request));
  confirmation.querySelector('#storage-confirm-title').textContent=title;
  confirmation.querySelector('[value=clean]').textContent=title;
  confirmation.querySelector('[data-storage-confirm-selection]').textContent=summary;
  confirmation.querySelector('#storage-confirm-details').textContent=details;
  confirmation.returnValue='';
  confirmation.showModal();
 }
 function offlineFailure(button,message){
  const controls=button.closest('.offline-actions');
  button.setAttribute('data-stale','');
  button.title=message;
  const errorRow=node('div',null,'profile-alert');
  errorRow.id='offline-error-'+button.dataset.offlineProfile;
  errorRow.setAttribute('role','alert');
  button.setAttribute('aria-describedby',errorRow.id);
  errorRow.append(node('p',message));
  if(!controls.querySelector('[data-retry-profile]')){
   const retry=action(t('重新扫描'),load);
   retry.dataset.retryProfile=button.dataset.offlineProfile;
   errorRow.append(retry);
  }
  controls.append(errorRow);
 }
 async function clean(request){
  busy=true;selection();
  const feedback=field('[data-storage-result]');
  feedback.hidden=false;
  feedback.textContent=t('正在清理所选项目…');
  const offline=plan.items.find(item=>item.kind==='browser_offline'&&request.ids.includes(item.id));
  const button=offline&&field('[data-offline-profile="'+offline.name+'"]');
  const original=button?.textContent;
  if(button){
   button.setAttribute('aria-busy','true');
   button.textContent=feedback.textContent;
  }
  try{
   const result=await api('/api/storage/clean',request);
   overview(result.overview);
   feedback.textContent=t('已清理项目：')+result.removed.length+(result.failed.length?' · '+t('部分文件被占用，未能清理：')+result.failed.join(', '):'');
   try{
    await scan();
    if(offline&&result.failed.length){
     const current=field('[data-offline-profile="'+offline.name+'"]');
     if(current)offlineFailure(current,t('部分文件被占用，未能清理：')+profileTitle(offline.name));
    }
   }catch(error){field('[data-storage-status]').textContent=error.message}
  }catch(error){
   feedback.textContent=error.message;
   if(button){
    button.removeAttribute('aria-busy');
    button.textContent=original;
    offlineFailure(button,error.message);
   }
  }finally{busy=false;selection()}
 }
 function open(){create();dialog.showModal();void load()}
 globalThis.StellarStorage={syncLibrary,bind(options){
  ({api,bindBackdropDismiss}=options);
  document.querySelector('#storage-open').onclick=open;
  document.querySelector('#sidebar-storage').onclick=open;
  window.addEventListener('storage',event=>{
   if(event.key===cacheKey&&event.storageArea===localStorage)readCache(event.newValue);
  });
 }};
})();
