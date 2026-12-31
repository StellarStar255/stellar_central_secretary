/* Local controls only: QR secrets and approvals never leave the desktop UI. */
(()=>{
 const $=s=>document.querySelector(s),t=k=>StellarI18n.t(k),esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));let api,working=false,expiry=0,endpoint='',inviteEndpoint='',editingId='',deviceMarkup='';
 function deviceRow(device){
  const paired=new Date(device.created),pairedTime=device.created&&!Number.isNaN(paired.getTime())?paired.toLocaleString(StellarI18n.locale):'';
  const details=[device.nickname?device.name:'',pairedTime?t('配对时间')+' · '+pairedTime:''].filter(Boolean).join(' · ');
  return `<div class="mobile-device"><span class="mobile-device-name"><strong>${esc(device.nickname||device.name)}</strong>${details?`<small class="muted">${esc(details)}</small>`:''}</span><button class="secondary" data-rename="${esc(device.id)}">${esc(t('修改备注'))}</button><button class="secondary" data-revoke="${esc(device.id)}">${esc(t('移除设备'))}</button></div>`;
 }
 function endEdit(focus=false){
  const id=editingId;editingId='';$('#mobile-device-editor').hidden=true;
  if(focus)$('#mobile-devices').querySelector('[data-rename="'+CSS.escape(id)+'"]')?.focus();
 }
 function editDevice(device){
  if(!device)return;
  editingId=device.id;const editor=$('#mobile-device-editor'),input=$('#mobile-device-nickname');
  input.value=device.nickname||'';$('#mobile-device-edit-error').textContent='';editor.hidden=false;input.focus();input.select();
 }
 function choices(select,rows){
  const before=select.value;
  if(select.options.length===rows.length && rows.every(([value,label],i)=>select.options[i].value===value&&select.options[i].text===label))return;
  select.replaceChildren(...rows.map(([value,label])=>new Option(label,value)));
  if(rows.some(([v])=>v===before))select.value=before;
 }
 let hosts=[],currentRelay='',relayMessage='';
 function relayFeedback(message=''){
  relayMessage=message;
  showRelayResult();
 }
 function showRelayResult(error){
  const result=$('#relay-result'),text=error?t(error):StellarI18n.message(relayMessage);
  if(result.textContent!==text)result.textContent=text;
 }
 function authMode(mode){
  $('#relay-password').value='';
  $('#relay-auth').value=mode;
  $('#relay-password-row').hidden=mode!=='password';
  authHelp();
 }
 function authHelp(){
  $('#relay-help').textContent=t($('#relay-auth').value==='password'?'密码仅用于本次操作，不保存。修复或卸载时需重新输入。':'使用系统 SSH 配置，每十分钟自动检查和修复。');
 }
 function selectedHost(){
  const host=hosts.find(h=>h.ip===$('#relay-host').value);
  $('#relay-user').value=host?.user||'';
  $('#relay-port').value=host?.ssh_port||22;
  $('#relay-password').value='';
  relayFeedback();
 }
 function relayState(data){
  const box=$('#smart-relay'),record=data.relay;
  box.hidden=!data.enabled||data.company_mode||(!data.devices.length&&!record);
  if(box.dataset.policy!==data.policy_id||box.hidden){
   hosts=[];currentRelay='';authMode('key');
   box.open=false;$('#relay-fields').hidden=true;relayFeedback();
   $('#relay-user').value='';$('#relay-host').replaceChildren();$('#relay-phone').replaceChildren();
  }
  box.dataset.policy=data.policy_id;
  $('#relay-setup').hidden=!!record;$('#relay-manage').hidden=!record;
  const identity=record?[record.host,record.user,record.auth].join('|'):'';
  if(currentRelay!==identity){currentRelay=identity;authMode(record?.auth||'key')}
  $('#relay-auth-panel').hidden=!record&&$('#relay-fields').hidden;
  $('#relay-install').hidden=!!record;
  $('#relay-speed').hidden=!record?.bytes_per_second;
  $('#relay-speed').textContent=record?.bytes_per_second?t('电脑到中继')+' · '+(record.bytes_per_second/1048576).toFixed(2)+' MiB/s':'';
  $('#relay-info').textContent=record?record.user+'@'+record.host+':'+record.listen+'\n'+record.phone+' → '+record.desktop+':'+record.port:'';
  $('#relay-enabled').checked=!!record?.enabled;
  $('#relay-enabled').disabled=$('#relay-repair').disabled=!!record&&!data.devices.some(device=>device.id===record.device);
  choices($('#relay-device'),data.devices.map(d=>[d.id,d.nickname||d.name]));
  authHelp();
  showRelayResult(data.relay_error);
 }
 function relayAction(operation,fields={}){
  return action(async()=>{
   const box=$('#smart-relay');
   const policy_id=box.dataset.policy;
   const groups=box.querySelectorAll('fieldset');groups.forEach(f=>f.disabled=true);
   if(['install','remove','repair'].includes(operation)){
    fields.auth=$('#relay-auth').value;
    if(fields.auth==='password'){
     fields.password=$('#relay-password').value;
     $('#relay-password').value='';
     if(!fields.password){relayFeedback('请输入 SSH 密码');groups.forEach(f=>f.disabled=false);$('#relay-password').focus();return}
    }
   }
   relayFeedback('正在处理…');
   try{
    const data=await api('/api/mobile/relay',{action:operation,policy_id,...fields});
    if(operation==='discover'){
     hosts=data.hosts;
     choices($('#relay-host'),hosts.map(n=>[n.ip,(n.recommended?'★ Smart Terminal · ':'')+(n.alias&&n.alias!==n.ip?n.alias:n.name)+' · '+n.ip]));
     selectedHost();
     choices($('#relay-phone'),data.phones.map(n=>[n.ip,n.name+' · '+n.ip]));
     $('#relay-fields').hidden=!data.hosts.length||!data.phones.length;
     $('#relay-auth-panel').hidden=$('#relay-fields').hidden;
     relayFeedback($('#relay-fields').hidden?'请让 Linux 主机和手机同时连接 Tailscale':'');
    }else{
     if(operation==='remove')$('#relay-fields').hidden=true;
     render(data);relayFeedback(operation==='install'?'中继已启用，手机重新连接后自动同步':'设置已保存')
    }
   }catch(error){
    render(await api('/api/mobile'));relayFeedback(error.originalMessage||error.message);
    if(error.originalMessage==='SSH 密钥登录失败，请检查用户名或改用密码')authMode('password');
   }finally{groups.forEach(f=>f.disabled=false)}
  });
 }
 function render(data){
  relayState(data);
  const company=$('#mobile-company');
  company.hidden=!data.company_mode;$('#mobile-normal-hint').hidden=data.company_mode;
  company.dataset.policy=data.policy_id;
  for(const input of company.querySelectorAll('input')){
   input.closest('label').hidden=input.value!=='lan'&&!data.nearby_supported;
   input.checked=data.company_routes?.includes(input.value)??false;
  }
  endpoint=JSON.stringify([data.server_id,data.port,data.addresses,data.company_routes]);if(expiry&&inviteEndpoint!==endpoint)expiry=1;
  $('#mobile-state').textContent=data.enabled?t('手机连接已开启'):t('手机连接已关闭');$('#mobile-enable').hidden=data.enabled||data.company_mode;$('#mobile-disable').hidden=!data.enabled;$('#mobile-invite').hidden=!data.enabled;
  $('#mobile-address').textContent=data.enabled?(data.addresses.length?data.addresses.map(a=>(data.tailscale_candidates?.includes(a)?'Tailscale · ':'')+'https://'+(a.includes(':')?'['+a+']':a)+':'+data.port).join('\n'):data.company_mode?'':t('未找到可用地址，请连接局域网或开启 Tailscale')):'';
  $('#mobile-warning').textContent=data.error?t(data.error):data.company_routes?.some(route=>route!=='lan')&&!data.nearby_active?t('附近连接不可用'):'';
  $('#mobile-pending').innerHTML=data.pending.map(p=>`<div class="mobile-device"><strong>${esc(p.name)}</strong><p>${esc(t('请核对手机与电脑显示的数字一致：'))}<b>${esc(p.code)}</b></p><button class="primary" data-approve="${esc(p.id)}">${esc(t('允许配对'))}</button> <button class="secondary" data-reject="${esc(p.id)}">${esc(t('拒绝'))}</button></div>`).join('');
  const markup=data.devices.map(deviceRow).join('')||`<p>${esc(t('尚未配对手机'))}</p>`;
  if(markup!==deviceMarkup){$('#mobile-devices').innerHTML=markup;deviceMarkup=markup}
  $('#mobile-devices').querySelectorAll('[data-rename]').forEach(b=>b.onclick=()=>editDevice(data.devices.find(d=>d.id===b.dataset.rename)));
  $('#mobile-pending').querySelectorAll('[data-approve],[data-reject]').forEach(b=>b.onclick=()=>action(async()=>{render(await api('/api/mobile/decide',{id:b.dataset.approve||b.dataset.reject,approve:!!b.dataset.approve}));$('#mobile-qr').hidden=true;expiry=0;$('#mobile-qr-expiry').textContent=''}));
  $('#mobile-devices').querySelectorAll('[data-revoke]').forEach(b=>b.onclick=()=>action(async()=>render(await api('/api/mobile/revoke',{id:b.dataset.revoke}))));
  if(data.enabled&&expiry>=Date.now()/1000&&!$('#mobile-qr').hidden)$('#mobile-qr-expiry').textContent=t('用手机配套 App 扫码，二维码 5 分钟内有效。');
  if(!data.enabled||expiry<Date.now()/1000){$('#mobile-qr').hidden=true;$('#mobile-qr-expiry').textContent=expiry&&data.enabled?t('二维码已失效，请刷新'):''}
 }
 async function action(fn){if(working)return;working=true;$('#mobile-warning').textContent='';try{await fn()}catch(e){$('#mobile-warning').textContent=StellarI18n.message(e.message)}finally{working=false}}
 async function invite(){render(await api('/api/mobile'));const result=await api('/api/mobile/invite',{});inviteEndpoint=endpoint;expiry=result.expires;$('#mobile-qr').src=result.qr;$('#mobile-qr').hidden=false;$('#mobile-qr-expiry').textContent=t('用手机配套 App 扫码，二维码 5 分钟内有效。')}
 function bind(options){({api}=options);$('#mobile-open').onclick=()=>action(async()=>{$('#mobile-dialog').showModal();render(await api('/api/mobile'))});$('#mobile-enable').onclick=()=>action(async()=>{render(await api('/api/mobile/enable',{}));await invite()});$('#mobile-disable').onclick=()=>action(async()=>{render(await api('/api/mobile/disable',{}));expiry=0});$('#mobile-invite').onclick=()=>action(invite);
  const company=$('#mobile-company');
  $('#relay-auth').onchange=e=>authMode(e.target.value);
  $('#relay-host').onchange=selectedHost;
  $('#smart-relay').ontoggle=()=>{if(!$('#smart-relay').open)$('#relay-password').value=''};
  $('#mobile-dialog').addEventListener('close',()=>{$('#relay-password').value=''});
  $('#relay-discover').onclick=()=>relayAction('discover',{recommend:$('#relay-recommend').checked});
  $('#relay-install').onclick=()=>relayAction('install',{approved:true,ssh_port:Number($('#relay-port').value),user:$('#relay-user').value.trim(),host:$('#relay-host').value,phone:$('#relay-phone').value,device:$('#relay-device').value});
  $('#relay-enabled').onchange=e=>relayAction('toggle',{enabled:e.target.checked});
  $('#relay-repair').onclick=()=>relayAction('repair');
  $('#relay-remove').onclick=()=>{if(confirm(t('卸载中继')+'?'))relayAction('remove',{approved:true})};
  $('#company-mobile-open').onclick=()=>$('#mobile-open').click();
  company.onchange=event=>{
   if(working){event.target.checked=!event.target.checked;return}
   const routes=Array.from(company.querySelectorAll('input:checked'),item=>item.value);
   company.disabled=true;
   action(async()=>{
    try{render(await api('/api/mobile/company-routes',{routes,policy_id:company.dataset.policy}))}
    catch(error){render(await api('/api/mobile'));throw error}
    finally{company.disabled=false}
   });
  };
  const editor=$('#mobile-device-editor');
  editor.onsubmit=event=>{
   event.preventDefault();if(!editingId)return;
   const id=editingId,nickname=$('#mobile-device-nickname').value;
   return action(async()=>{
    try{render(await api('/api/mobile/rename',{id,nickname}));if(editingId===id)endEdit(true)}
    catch(error){if(editingId===id)$('#mobile-device-edit-error').textContent=StellarI18n.message(error.message)}
   });
  };
  $('#mobile-device-cancel').onclick=()=>endEdit(true);
  $('#mobile-dialog').addEventListener('close',()=>endEdit());
  setInterval(()=>{if($('#mobile-dialog').open&&!working&&!editingId)action(async()=>render(await api('/api/mobile')))},2000);
 }
 globalThis.StellarMobile={bind};
})();
