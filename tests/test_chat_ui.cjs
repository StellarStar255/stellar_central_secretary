const fs=require('fs'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync('secretary/static/index.html','utf8');
const elements=new Map();
function element(){return {value:'',textContent:'',innerHTML:'',disabled:false,hidden:false,open:false,style:{},dataset:{},scrollHeight:100,scrollTop:0,clientHeight:500,classList:{add(){},remove(){},toggle(){}},querySelectorAll(){return[]},querySelector(){return element()},addEventListener(type,callback){this.listeners??={};(this.listeners[type]??=[]).push(callback)},focus(){},showModal(){this.open=true},close(){this.open=false},append(){}}}
for(const id of html.matchAll(/id="([^"]+)"/g))elements.set('#'+id[1],element());
const messageList=elements.get('#messages');
messageList.children=[];
function messageNode(markup){
 const node=element();node.markup=markup;node.dataset.message=markup.match(/data-message="([^"]+)"/)[1];
 node.remove=()=>messageList.children.splice(messageList.children.indexOf(node),1);
 node.insertAdjacentHTML=(_,html)=>messageList.insertBefore(messageNode(html),node);
 return node;
}
Object.defineProperty(messageList,'innerHTML',{get:()=>messageList.children.map(node=>node.markup).join('')});
messageList.insertBefore=(node,target)=>{
 if(messageList.children.includes(node))node.remove();
 const index=target?messageList.children.indexOf(target):messageList.children.length;
 messageList.children.splice(index,0,node);
};
messageList.insertAdjacentHTML=(_,html)=>messageList.insertBefore(messageNode(html),null);
elements.get('#backend').value='codex';elements.get('#input-mode').value='auto';
const timerDelays=[],calls=[],stored=new Map(),listeners={};let rejectNextConfirmation=false,failNextConfirmation=false;let archive=[];let captureCapability=true,captureReplyMode='current',askReply=null;
const context={URL,AbortController,console,crypto:require('crypto').webcrypto,setTimeout:(callback,delay)=>{timerDelays.push(delay);return 1},clearTimeout(){},setInterval(){},clearInterval(){},navigator:{clipboard:{writeText:async()=>{}}},localStorage:{getItem:k=>stored.get(k),setItem:(k,v)=>stored.set(k,v)},window:{innerWidth:1200,addEventListener(){}},document:{body:element(),hidden:false,querySelector(selector){if(!elements.has(selector))throw Error('Missing DOM element '+selector);return elements.get(selector)},querySelectorAll(){return[]},addEventListener(type,callback){(listeners[type]??=[]).push(callback)},createElement:()=>element()},fetch:async(path,options)=>{
 const body=options?.body?JSON.parse(options.body):undefined;calls.push({path,body});
 let data;if(path==='/api/status')data={token:'test',capabilities:captureCapability?{conversation_capture:true,manual_browser_login:true,profile_window_reuse:true,in_place_browser_read:true}:{},settings:{backend:'codex',auto_ai:true},backends:{codex:true,claude:true,gemini:true},data_dir:'/tmp/test'};
 else if(path.endsWith('/confirm-login')){
  if(rejectNextConfirmation){rejectNextConfirmation=false;return{ok:false,status:403,json:async()=>({error:'请求验证失败'})}}
  if(failNextConfirmation){failNextConfirmation=false;return{ok:false,status:400,json:async()=>({error:'登录任务已经结束，请重新打开浏览器'})}}
  archive[0].state='confirming_login';data={login_confirmed:true,item:archive[0]};
 }
 else if(path.endsWith('/capture'))data=captureReplyMode==='current'?{capture_started:true,item:archive[0]}:{ok:true};
 else if(path.startsWith('/api/items/')&&options?.method==='POST'){archive.find(i=>i.id===path.split('/').pop()).state='processing';data={ok:true}}
 else if(path.startsWith('/api/items'))data=archive;
 else if(path==='/api/dashboard')data={items:archive,total:archive.length,categories:[...new Set(archive.map(item=>item.category))]};
 else if(path==='/api/ingest'&&body.url&&archive.some(item=>item.url===body.url)){data={created:false,updated:false,item:archive.find(item=>item.url===body.url)}}
 else if(path==='/api/ingest'){const item={id:'a'+archive.length,title:body.url||'笔记',url:body.url||'',kind:body.url?'link':'note',category:'未分类',state:'pending',text:body.text||'',summary:'',tags:[],created:new Date().toISOString()};archive.push(item);data={created:true,item}}
 else if(path==='/api/conversations')data=body||{conversations:[],activeId:''};
 else if(path==='/api/proxy/check')data={ok:true,message:'代理端口可以连接'};
 else if(path==='/api/model-connection/test')data={ok:true};
 else if(path==='/api/interface')data={ok:true,mode:body.mode};
 else if(path==='/api/ask')data=askReply||{answer:'这是带来源的答案。',sources:[{number:1,item_id:'a0',title:'来源资料'}]};
 else throw Error('unexpected API '+path);
 return{ok:true,json:async()=>data};
}};
context.HTMLDialogElement=class {show(){}showModal(){}};
const observed=new Set();
context.ResizeObserver=class {
 constructor(callback){assert.equal(typeof callback,'function')}
 observe(target){observed.add(target)}
};
vm.createContext(context);for(const file of ['i18n-data.js','i18n.js','drafts.js','model-proxy-ui.js','local-paths.js','app.js'])vm.runInContext(fs.readFileSync('secretary/static/'+file,'utf8'),context);
assert(observed.has(elements.get('#map-tree'))&&observed.has(elements.get('#map-viewport')));
context.sampleUrl='https://catalog.example.invalid/collections/fiction/reading-list?sort=title&edition=paperback&filter=short%20stories&view=compact#chapter-two';
for(const render of ['plainTextLinks','archiveReadingText']){
 const output=vm.runInContext(render+'("归档\\n周末阅读清单\\n"+sampleUrl+"。")',context);
 assert(output.includes('href="'+context.sampleUrl.replaceAll('&','&amp;')+'"'));
 assert(output.includes('</a>。'));
}
assert(!vm.runInContext('readerInline("`"+sampleUrl+"`")',context).includes('href='));
const inlineLinks=text=>vm.runInContext('readerInline('+JSON.stringify(text)+')',context);
for(const url of ["https://example.com/O'Reilly_(book)",'http://[::1]:8000/a_b?q=x%26y#section']){
 const safeUrl=url.replaceAll("'",'&#39;');
 for(const markup of [url,'[('+url+')].','('+url+').','**'+url+'**','【'+url+'】']){
  assert(inlineLinks(markup).includes('href="'+safeUrl+'"'),markup);
 }
}
assert(inlineLinks('[详情](https://example.com/书目_(插图版)?id=1)').includes('href="https://example.com/书目_(插图版)?id=1"'));
assert.equal((inlineLinks('[打开](https://example.com) 和 https://example.org。').match(/<a /g)||[]).length,2);
assert(!inlineLinks('javascript:alert(1) file:///tmp/example https://:bad').includes('<a '));
assert(!vm.runInContext('archiveReadingText("```text\\n"+sampleUrl+"\\n```")',context).includes('<a '));
// Archived summaries keep their own language even when the UI language changes.
for(const messages of Object.values(context.StellarTranslations)){
 const partial=messages['【PDF 前 5 页概览】仅基于文件前 5 页可读取文字，未总结后续页面。'];
 const full=messages['【PDF 全文摘要】基于全部已提取文字分段整理。'];
 for(const [scope,expected] of [[partial,true],[full,false]]){
  context.localizedItem={summary:scope+'\n\nExample summary',tags:[]};
  const view=vm.runInContext('libraryPresentation(localizedItem)',context);
  assert.equal(view.summary,'Example summary');
  assert.equal(view.scope,scope.trim());
  assert.equal(view.partial,expected);
 }
 context.localizedItem={summary:'Example summary',tags:[messages['前部概览']]};
 assert(vm.runInContext('libraryPresentation(localizedItem).partial',context));
}
context.timetableText='【组合资料概览】图片以缩略图读取。\n\n第9周课程表。周一第3节为实验。周一第6节课程标注“非本周”。周二有自习，具体开始时间未显示。';
const timetable=vm.runInContext('archiveSummaryText(timetableText)',context);
assert(timetable.includes('<h4>周一</h4><p>第3节为实验。</p><p>第6节课程标注“非本周”。</p>'));
assert(timetable.includes('<h4>周二</h4><p>有自习，具体开始时间未显示。</p>'));
assert(timetable.indexOf('summary-scope')>timetable.indexOf('具体开始时间'));
const sample='用户：\n解释一下 ETF\n\nChatGPT：\n## 基金\n\n**重点**\n\n1. 第一项\n2. 第二项\n\n```text\n用户：\n<script>alert(1)</script>\n```\n\n用户：\n继续\n\nClaude：\n[原件](https://example.com)';
context.readerSample=sample;
assert.equal(vm.runInContext('parseArchivedConversation(readerSample).length',context),4);
const rendered=vm.runInContext('renderArchivedBody({kind:"link",text:readerSample})',context);
assert.equal((rendered.match(/class="reader-turn /g)||[]).length,4);
assert(rendered.includes('reader-user')&&rendered.includes('reader-assistant'));
assert(rendered.includes('<strong>重点</strong>')&&rendered.includes('<ol><li>第一项</li><li>第二项</li></ol>'));
assert(rendered.includes('&lt;script&gt;alert(1)&lt;/script&gt;')&&!rendered.includes('<script>'));
assert(rendered.includes('rel="noopener noreferrer"'));
assert(!vm.runInContext('readerMarkdown("[恶意](javascript:alert(1))")',context).includes('href='));
assert.equal(vm.runInContext('parseArchivedConversation("普通文章\\n用户：\\n正文\\nChatGPT：\\n正文").length',context),0);
assert(vm.runInContext('renderArchivedBody({kind:"file",text:readerSample})',context).includes('detail-text'));
async function flush(){for(let i=0;i<12;i++)await new Promise(r=>setImmediate(r))}
(async()=>{
 await flush();assert.equal(elements.get('#model-label').textContent,'ChatGPT · Codex');
 assert(html.includes('<option value="gemini">Gemini · Gemini CLI</option>'));
 elements.get('#backend').value='gemini';for(const change of elements.get('#backend').listeners.change)change();assert.equal(elements.get('#model-label').textContent,'Gemini');assert.equal(elements.get('#gemini-cli-help').hidden,false);
 elements.get('#backend').value='codex';vm.runInContext('updateModelLabel()',context);
 assert.equal(elements.get('#model-proxy-mode').value,'auto');
 elements.get('#model-proxy-mode').value='custom';elements.get('#model-proxy-mode').listeners.input[0]();elements.get('#model-proxy-host').value='127.0.0.1';elements.get('#model-proxy-port').value='4567';
 vm.runInContext('StellarModelProxy.sync({mode:"direct",url:""})',context);assert.equal(elements.get('#model-proxy-mode').value,'custom');
 const beforeConnectionTimers=timerDelays.length;await elements.get('#model-connection-test').onclick();assert(timerDelays.slice(beforeConnectionTimers).includes(300000),'Model tests must not use the 12-second local-request deadline');
 const connection=calls.filter(c=>c.path==='/api/model-connection/test').pop();assert.equal(connection.body.backend,'codex');assert.deepEqual(connection.body.model_proxy,{mode:'custom',url:'http://127.0.0.1:4567'});
 const staleProxyRevision=vm.runInContext('StellarModelProxy.revision()',context);vm.runInContext('StellarModelProxy.saved({mode:"custom",url:"http://127.0.0.1:4567"})',context);context.staleProxyRevision=staleProxyRevision;vm.runInContext('StellarModelProxy.sync({mode:"auto"},null,staleProxyRevision)',context);assert.equal(elements.get('#model-proxy-mode').value,'custom');
 vm.runInContext('StellarModelProxy.saved({mode:"auto",url:""})',context);assert.equal(elements.get('#model-proxy-mode').value,'auto');
 elements.get('#capture-proxy-example').value='socks5:1080';elements.get('#capture-proxy-example').listeners.change[0]();
 assert.equal(elements.get('#capture-proxy-mode').value,'custom');assert.equal(elements.get('#capture-proxy-type').value,'socks5');assert.equal(elements.get('#capture-proxy-port').value,'1080');
 assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(StellarModelProxy.collectBrowser())',context)),{mode:'custom',url:'socks5://127.0.0.1:1080'});
 elements.get('#capture-proxy-port').value='';assert.throws(()=>vm.runInContext('StellarModelProxy.collectBrowser()',context),/端口数字/);
 vm.runInContext('StellarModelProxy.saved({mode:"auto"},{mode:"system"})',context);
 vm.runInContext('renderUpdate({current:"0.1.52",latest:"0.1.54",available:true,supported:false,phase:"idle"})',context);
 assert.equal(elements.get('#update-download').hidden,false);assert(elements.get('#update-status').textContent.includes('下载安装包'));
 vm.runInContext('renderUpdate({current:"0.1.52",latest:"0.1.54",available:true,supported:true,phase:"idle",recovery:{kind:"copy",original_install_dir:"D:/Stellar Secretary",has_log:true}})',context);
 assert.equal(elements.get('#update-recovery').hidden,false);
 assert(elements.get('#update-recovery-summary').textContent.includes('已从恢复副本启动旧版'));
 assert(elements.get('#update-repair-location').textContent.includes('D:/Stellar Secretary'));
 assert.equal(elements.get('#update-install').hidden,true);assert.equal(elements.get('#update-open-log').hidden,false);
 await elements.get('#update-open-log').onclick();
 assert(calls.some(c=>c.path==='/api/update/open-log'));
 vm.runInContext('renderUpdate({current:"0.1.52",latest:"0.1.54",available:true,supported:true,phase:"idle",recovery:{kind:"rolled_back",has_log:false}})',context);
 assert.equal(elements.get('#update-install').hidden,false);assert.equal(elements.get('#update-repair').hidden,true);
 assert.equal(elements.get('#update-open-log').hidden,true);


 const input=elements.get('#message-input'),form=elements.get('#composer-form');
 input.value='https://chatgpt.com/c/test';await form.onsubmit({preventDefault(){}});
 assert(calls.some(c=>c.path==='/api/ingest'&&c.body.url===inputUrl));
 function countAsk(){return calls.filter(c=>c.path==='/api/ask').length}
 assert.equal(countAsk(),0);assert(elements.get('#messages').innerHTML.includes('archive-card'));
 input.value='知识管理有哪些结论？';await form.onsubmit({preventDefault(){}});
 assert.equal(countAsk(),1);assert(elements.get('#messages').innerHTML.includes('这是带来源的答案'));
 elements.get('#input-mode').value='note';input.value='今天的产品研究笔记';await form.onsubmit({preventDefault(){}});
 assert(calls.some(c=>c.path==='/api/ingest'&&c.body.text==='今天的产品研究笔记'));
 assert.equal(countAsk(),1);assert(JSON.parse(stored.get('stellar.conversations.v1')).conversations[0].messages.length===6);
 captureCapability=false;
 const captureCount=calls.filter(c=>c.path.endsWith('/capture')).length;
 await assert.rejects(vm.runInContext('requestCapture("a0")',context),/旧版本/);
 assert.equal(calls.filter(c=>c.path.endsWith('/capture')).length,captureCount);
 assert.equal(elements.get('#service-alert').hidden,false);
 captureCapability=true;captureReplyMode='legacy';
 await assert.rejects(vm.runInContext('requestCapture("a0")',context),/未确认/);
 captureReplyMode='current';
 await vm.runInContext('requestCapture("a0")',context);
 assert.equal(elements.get('#service-alert').hidden,true);
 assert(elements.get('#toast').textContent.includes('任务已提交'));
 await vm.runInContext('confirmLogin("a0")',context);
 assert(calls.some(c=>c.path.endsWith('/confirm-login')));
 archive[0].state='waiting_login';await vm.runInContext('refresh()',context);
 assert(elements.get('#messages').innerHTML.includes('data-confirm-login'));
 const button={disabled:false,dataset:{confirmLogin:'a0'},hasAttribute(){return false}};
 const click={target:{closest(){return button}},preventDefault(){}};
 const before=calls.filter(c=>c.path.endsWith('/confirm-login')).length;
 rejectNextConfirmation=true;
 for(const handler of listeners.click)handler(click);
 assert(elements.get('#messages').innerHTML.includes('正在提交登录确认'));
 await flush();
 assert.equal(calls.filter(c=>c.path.endsWith('/confirm-login')).length,before+2);
 assert(elements.get('#messages').innerHTML.includes('正在准备读取'));
 archive[0].state='waiting_login';await vm.runInContext('refresh()',context);
 failNextConfirmation=true;for(const handler of listeners.click)handler(click);await flush();
 assert(elements.get('#messages').innerHTML.includes('操作失败：登录任务已经结束'));
 assert(!elements.get('#messages').innerHTML.includes('确认中…'));
 archive[0].state='error';archive[0].text_length=3658;await vm.runInContext('refresh()',context);
 assert(elements.get('#messages').innerHTML.includes('data-summarize'));
 const readsBefore=calls.filter(c=>c.path.endsWith('/capture')).length;
 await vm.runInContext('performCaptureAction("a0","summary")',context);
 assert(calls.some(c=>c.path==='/api/items/a0'&&c.body));
 assert.equal(calls.filter(c=>c.path.endsWith('/capture')).length,readsBefore);
 assert(elements.get('#messages').innerHTML.includes('使用已保存的正文'));
 elements.get('#new-chat').onclick();assert.equal(elements.get('#messages').innerHTML,'');assert.equal(archive.length,2);
 const askBeforeNotes=countAsk();elements.get('#input-mode').value='auto';
 for(const text of ['cd /mnt/data/example\n  tar -czf samples.tar.gz samples/','curl https://example.invalid/data?format=json','```bash\necho "what?"\n```','量化校准集应覆盖实际输入分布。','请保存以下命令：\ngit status']){
  const before=calls.length;input.value=text;await form.onsubmit({preventDefault(){}});
  assert(calls.slice(before).some(c=>c.path==='/api/ingest'&&c.body.text===text&&!c.body.url),text);
  assert(!calls.slice(before).some(c=>c.path==='/api/ingest'&&c.body.url),text);
  assert.equal(countAsk(),askBeforeNotes,text);
 }
 elements.get('#input-mode').value='group';input.value='一份纯文字组合资料';await form.onsubmit({preventDefault(){}});
 assert(calls.some(c=>c.path==='/api/ingest'&&c.body.text==='一份纯文字组合资料'&&!c.body.attachments));
 elements.get('#input-mode').value='auto';input.value='什么是量化校准集';await form.onsubmit({preventDefault(){}});assert.equal(countAsk(),askBeforeNotes+1);
 input.value='量化校准集有哪些要求';await form.onsubmit({preventDefault(){}});assert.equal(countAsk(),askBeforeNotes+2);
 elements.get('#input-mode').value='note';input.value='为什么命令中需要引号？';await form.onsubmit({preventDefault(){}});assert.equal(countAsk(),askBeforeNotes+2);
 elements.get('#input-mode').value='ask';input.value='tar -czf samples.tar.gz samples/';await form.onsubmit({preventDefault(){}});assert.equal(countAsk(),askBeforeNotes+3);
 elements.get('#new-chat').onclick();elements.get('#input-mode').value='library';elements.get('#input-mode').onchange();
 assert(input.placeholder.includes('补充条件'));
 const beforeLibraryArchive=archive.length;
 input.value='本地部署方案';await form.onsubmit({preventDefault(){}});
 let libraryCall=calls.filter(c=>c.path==='/api/ask').at(-1);
 assert.equal(libraryCall.body.library_chat,true);assert.deepEqual(libraryCall.body.history,[]);
 input.value='第二个呢';await form.onsubmit({preventDefault(){}});
 libraryCall=calls.filter(c=>c.path==='/api/ask').at(-1);
 assert.equal(libraryCall.body.history[0].question,'本地部署方案');assert.equal(libraryCall.body.history[0].answer,'这是带来源的答案。');
 assert.deepEqual(libraryCall.body.history[0].source_ids,['a0']);
 input.value='https://example.com 这份资料说了什么';await form.onsubmit({preventDefault(){}});
 assert.equal(archive.length,beforeLibraryArchive,'A library question containing a URL must not implicitly archive the link');
 assert.equal(calls.filter(call=>call.path==='/api/ask').at(-1).body.question,'https://example.com 这份资料说了什么');
 elements.get('#new-chat').onclick();input.value='继续';await form.onsubmit({preventDefault(){}});
 assert.deepEqual(calls.filter(c=>c.path==='/api/ask').at(-1).body.history,[],'New chats must not reuse previous context');
 elements.get('#archive-only').checked=true;input.value='只保存这段文字';await form.onsubmit({preventDefault(){}});
 assert.equal(archive.length,beforeLibraryArchive+1);elements.get('#archive-only').checked=false;
 const bareLink='https://chatgpt.com/c/12345678-1234-1234-1234-123456789abc?view=latest';
 const asksBeforeLinks=countAsk();
 for(const archiveOnly of [false,true]){
  elements.get('#archive-only').checked=archiveOnly;
  const before=calls.length;
  input.value=bareLink+'\n'+bareLink;await form.onsubmit({preventDefault(){}});
  const ingests=calls.slice(before).filter(call=>call.path==='/api/ingest');
  assert.deepEqual(ingests.map(call=>call.body),[{url:bareLink,context:'',archive_only:archiveOnly}]);
  assert.equal(elements.get('#input-mode').value,'library');
  const existing=archive.find(item=>item.url===bareLink);
  if(!archiveOnly){existing.summary='已有摘要';existing.state='ready'}
  else {assert.equal(archive.filter(item=>item.url===bareLink).length,1);assert(elements.get('#messages').innerHTML.includes('这份资料已经在知识库里了，可以直接打开查看。'))}
 }
 assert.equal(countAsk(),asksBeforeLinks);
 elements.get('#archive-only').checked=false;
 console.log('PASS: library follow-ups and sources, linked questions, bare URL archiving, new-chat isolation, archive-only override');
 elements.get('#new-chat').onclick();elements.get('#input-mode').value='auto';
 askReply={timings:{total_seconds:12.34,queue_seconds:0,planning_seconds:0,retrieval_seconds:0.01,image_seconds:0.1,answer_seconds:12.2,fast_followup:true},answer:'**已核对课程表**，仅覆盖旧周，不能推断今天。[2]',sources:[{number:1,item_id:'a0',title:'罗马皇位继承'},{number:2,item_id:'a1',title:'2026年第9周课程表',text:'周四上午 <课表原文>'},{number:3,item_id:'a2',title:'消费贷款'}],answer_evidence:{kind:'library',passage_count:3,history_turns:1,conditions:['只按这份课表判断'],pdf_pages:[{item_id:'a1',name:'schedule.pdf',pages:'1–2, 5'}]}};
 const beforeScheduleArchive=archive.length;
 input.value='我老婆今天下午有课吗？';await form.onsubmit({preventDefault(){}});
 assert.equal(calls.filter(c=>c.path==='/api/ask').at(-1).body.library_chat,true,'Auto questions must use the same context-aware library pipeline');
 assert(elements.get('#messages').innerHTML.includes('<strong>已核对课程表</strong>'));
 assert(elements.get('#messages').innerHTML.includes('<summary>本次使用的资料</summary>'));
 assert(elements.get('#messages').innerHTML.includes('只按这份课表判断'));
 assert(elements.get('#messages').innerHTML.includes('schedule.pdf · 1–2, 5'));
 assert(elements.get('#messages').innerHTML.includes('周四上午 &lt;课表原文&gt;'));
 assert(elements.get('#messages').innerHTML.includes('本次用时')&&elements.get('#messages').innerHTML.includes('12.3'));
 assert(elements.get('#messages').innerHTML.includes('省去检索规划请求'));
 assert(!elements.get('#messages').innerHTML.includes('罗马皇位继承'));
 assert(!elements.get('#messages').innerHTML.includes('消费贷款'));
 input.value='看下课程表再告诉我';await form.onsubmit({preventDefault(){}});
 const followupCall=calls.filter(c=>c.path==='/api/ask').at(-1).body;
 assert.equal(followupCall.library_chat,true);assert.equal(followupCall.history[0].question,'我老婆今天下午有课吗？');
 assert.deepEqual(followupCall.history[0].source_ids,['a1']);
 input.value='继续';await form.onsubmit({preventDefault(){}});
 assert.equal(archive.length,beforeScheduleArchive,'Follow-up instructions must not become archived notes');
 for(const clarification of ['这个课程表就是她的，依据这个判断就行','用这份即可','每天都按这个执行','对象是我妻子，不是我','明天下午','她换了一间教室']){
  input.value=clarification;await form.onsubmit({preventDefault(){}});
  assert.equal(calls.filter(c=>c.path==='/api/ask').at(-1).body.question,clarification);
  assert.equal(archive.length,beforeScheduleArchive,'All conversational clarifications must remain dialogue: '+clarification);
 }
 // Simulate upgrading an older conversation with a mistaken archive after QA.
 vm.runInContext("delete currentChat().dialogueActive;currentChat().messages.forEach(m=>delete m.knowledgeQuestion)",context);
 elements.get('#input-mode').value='note';input.value='以前被误存的补充';await form.onsubmit({preventDefault(){}});
 const afterMistake=archive.length;elements.get('#input-mode').value='auto';
 input.value='这个课程表就是她的，依据这个判断就行';await form.onsubmit({preventDefault(){}});
 assert.equal(archive.length,afterMistake,'An intermediate archive must not erase earlier QA intent');
 elements.get('#archive-only').checked=true;elements.get('#archive-only').onchange();
 assert(elements.get('#composer-hint').textContent.includes('不会回答'));
 assert.equal(elements.get('#resume-conversation').hidden,false);
 elements.get('#resume-conversation').onclick();assert.equal(elements.get('#archive-only').checked,false);
 elements.get('#archive-only').checked=true;elements.get('#new-chat').onclick();
 assert.equal(elements.get('#archive-only').checked,false,'Archive-only must not leak into a new chat');
 elements.get('#input-mode').value='note';input.value='看下课程表再告诉我';await form.onsubmit({preventDefault(){}});
 assert.equal(archive.length,afterMistake+1,'An explicit archive choice must still take priority');askReply=null;
 console.log('PASS: screenshot regression: automatic schedule question, non-question follow-up, only cited sources in history/UI, safe Markdown and explicit archive override');
 elements.get('#new-chat').onclick();elements.get('#input-mode').value='auto';
 const beforeSocialArchive=archive.length;
 askReply={answer:'你好呀！我在。',sources:[],local_reply:true,timings:{total_seconds:0.001,model_calls:0,local_reply:true}};
 input.value='你好呀';await form.onsubmit({preventDefault(){}});
 assert.equal(archive.length,beforeSocialArchive,'A fresh greeting must be conversation');
 assert.equal(calls.filter(c=>c.path==='/api/ask').at(-1).body.question,'你好呀');
 assert(elements.get('#messages').innerHTML.includes('本地即时回复'));
 askReply={answer:'课程表说明。[1]',sources:[{number:1,item_id:'a1',title:'课程表'}]};
 input.value='找一下课程表';await form.onsubmit({preventDefault(){}});
 assert.deepEqual(calls.filter(c=>c.path==='/api/ask').at(-1).body.history,[],'Greetings must not fill evidence history');
 askReply={answer:'不客气。',sources:[],local_reply:true,timings:{total_seconds:0,local_reply:true}};
 input.value='谢谢';await form.onsubmit({preventDefault(){}});
 askReply=null;input.value='依据这个判断就行';await form.onsubmit({preventDefault(){}});
 const afterSocialHistory=calls.filter(c=>c.path==='/api/ask').at(-1).body.history;
 assert.equal(afterSocialHistory.length,1);assert.equal(afterSocialHistory[0].question,'找一下课程表');
 assert.deepEqual(afterSocialHistory[0].source_ids,['a1']);
 elements.get('#input-mode').value='note';input.value='你好呀';await form.onsubmit({preventDefault(){}});
 assert.equal(archive.length,beforeSocialArchive+1,'An explicit note still overrides a greeting');
 console.log('PASS: instant greeting UI, no accidental archive, preserved source context after thanks, explicit note override');
 for(const selected of ['auto','library','ask']){
  vm.runInContext('currentChat().dialogueActive=true',context);elements.get('#input-mode').value=selected;
  const raw='建档：\n周六上午11:00带测试对象去复查 '+selected;
  calls.length=0;elements.get('#message-input').value=raw;
  await elements.get('#composer-form').onsubmit({preventDefault(){}});
  const saved=calls.find(call=>call.path==='/api/ingest');assert(saved);assert.equal(saved.body.text,raw);assert.equal(saved.body.title,raw.split('\n')[1]);
  assert(!calls.some(call=>call.path==='/api/ask'||call.path==='/api/ask/start'),'Explicit archive must not invoke conversation answering');
 }
 console.log('PASS: explicit 建档 saves through ingestion in auto/library/ask, preserves raw content and uses a meaningful title');
 console.log('PASS: automatic command/knowledge archiving, literal whitespace and URLs retained, no retrieval or URL fetch for commands, explicit archive/ask overrides and text-only group');
 console.log('PASS: startup, link archive, question with sources, save note, history persistence, new chat preserves archive, legacy backend and false-success rejection, delegated confirmation click, expired-token retry, persistent failure feedback');
})().catch(e=>{console.error(e);process.exitCode=1});
const inputUrl='https://chatgpt.com/c/test';
// Rich text regression checks are also run by CI with the existing UI harness.
const markdownTable=vm.runInContext('readerMarkdown("| 需求 | 普通基金 | ETF |\\n| --- | --- | --- |\\n| **定投** | 更方便 | 取决于券商 |")',context);
assert(markdownTable.includes('<table>')&&markdownTable.includes('<th scope="col">需求</th>')&&markdownTable.includes('<strong>定投</strong>'));
assert(vm.runInContext('readerMarkdown("需求\\t普通基金\\tETF\\n定投\\t更方便\\t券商功能")',context).includes('<table>'));
assert.equal(vm.runInContext('readerInline("*斜体*、~~旧文~~、__粗体__ 和 file_name_id")',context),'<em>斜体</em>、<del>旧文</del>、<strong>粗体</strong> 和 file_name_id');
const chartFixture={version:1,background:'#111',tree:{tag:'svg',attrs:{viewBox:'0 0 600 240',width:600,height:240},children:[{tag:'path',attrs:{d:'M0 100 L300 50 L600 10',stroke:'#e99a65','stroke-width':2},children:[]},{tag:'text',attrs:{x:20,y:200,fill:'white'},text:'2018 <标签>',children:[]}]}};
context.chartFixture=chartFixture;
const chartMarkup=vm.runInContext('readerMarkdown("```stellar-chart\\n"+JSON.stringify(chartFixture)+"\\n```")',context);
assert(chartMarkup.includes('<svg')&&chartMarkup.includes('<path')&&chartMarkup.includes('2018 &lt;标签&gt;'));
context.chartAttack={version:1,tree:{tag:'svg',attrs:{viewBox:'0 0 500 200',onload:'alert(1)'},children:[{tag:'text',attrs:{onclick:'alert(2)',fill:'url(https://example.com/track)'},text:'<img onerror=alert(3)>',children:[]}]}};
const safeChart=vm.runInContext('readerChart(JSON.stringify(chartAttack))',context);
assert(!safeChart.includes(' onload=')&&!safeChart.includes(' onclick=')&&!safeChart.includes('url(')&&safeChart.includes('&lt;img'));
context.chartAttack.tree.children.push({tag:'script',text:'alert(1)'});
assert(vm.runInContext('readerChart(JSON.stringify(chartAttack))',context).includes('无法显示'));
assert(!vm.runInContext('readerMarkdown("```json\\n{\\"x\\":\\"<svg onload=evil()>\\"}\\n```")',context).includes('<svg'));
assert.equal(fs.readFileSync('browser-extension/extract.js','utf8'),fs.readFileSync('secretary/static/extract.js','utf8'));
console.log('PASS: markdown and legacy tables, chart snapshots, untrusted SVG rejection, shared extension extractor');

context.legendChart={...chartFixture,legend:[{label:'系列 <甲>',color:'#123456'}],dataText:'原始数据 <script>test</script>'};
const withLegend=vm.runInContext('readerChart(JSON.stringify(legendChart))',context);
assert(withLegend.includes('reader-chart-legend')&&withLegend.includes('系列 &lt;甲&gt;')&&withLegend.includes('查看图表数据与说明'));
assert(withLegend.includes('&lt;script&gt;test&lt;/script&gt;')&&!withLegend.includes('<script>'));

// Keep the last sourced topic available after a stretch of general conversation.
context.anchorChat={messages:[{id:'anchor-q',role:'user',text:'我老婆的课程表',knowledgeQuestion:true},{id:'anchor-a',role:'assistant',text:'课表内容。[1]',sources:[{item_id:'a'.repeat(32),number:1}]}]};
for(let i=0;i<8;i++)context.anchorChat.messages.push({id:'q'+i,role:'user',text:'闲聊第'+i+'轮',knowledgeQuestion:true},{id:'a'+i,role:'assistant',text:'普通对话'});
context.anchorChat.messages.push({id:'current',role:'user',text:'那周二呢？'});
const anchored=JSON.parse(vm.runInContext('JSON.stringify(knowledgeHistory(anchorChat,anchorChat.messages.at(-1)))',context));
assert.equal(anchored.length,6);assert.equal(anchored[0].question,'我老婆的课程表');assert.equal(anchored[0].source_ids[0],'a'.repeat(32));

for(const value of ['建档：\n测试安排','请帮我建档：测试安排','存档：测试安排','建立档案：测试安排','归档：测试安排']){
 context.archiveCase=value;
 for(const mode of ['auto','library','ask']){context.archiveMode=mode;assert.equal(vm.runInContext('resolveInputMode(archiveCase,archiveMode,false,true)',context),'note')}
}
for(const value of ['建档是什么？','建档功能怎么用？','为什么不能建档？','不要建档，先解释','“建档：”是什么意思？','这个课程表就是她的，依据这个判断就行']){
 context.archiveCase=value;assert.equal(vm.runInContext('archiveInstruction(archiveCase)',context),null);assert.equal(vm.runInContext('resolveInputMode(archiveCase,"library",false,true)',context),'library');
}
context.contextSaveChat={messages:[{id:'arrangement',role:'user',text:'周六上午11:00带测试对象去复查',createdAt:'2026-11-13T08:00:00Z'},{id:'reply',role:'assistant',text:'模型推测的其他安排'},{id:'failed-save',role:'user',text:'建档'},{id:'failed',role:'assistant',text:'Failed to fetch',error:true},{id:'current-save',role:'user',text:'建档'}]};
const contextualNote=JSON.parse(vm.runInContext('JSON.stringify(archiveNote("建档",contextSaveChat,contextSaveChat.messages.at(-1)))',context));
assert.equal(contextualNote.text,'周六上午11:00带测试对象去复查');assert.equal(contextualNote.note_reference,'2026-11-13T08:00:00Z');assert(!contextualNote.text.includes('模型'));
assert.throws(()=>vm.runInContext('archiveNote("建档",{messages:[]})',context),/没有找到/);
assert.throws(()=>vm.runInContext('archiveNote("建档",{messages:[{role:"user",text:"你好呀"}]})',context),/没有找到/);
assert.equal(vm.runInContext('archiveNote("建档：新内容",contextSaveChat).text',context),'建档：新内容');
console.log('PASS: contextual archive uses the previous user material and its timestamp, skips failed bare-save attempts, never saves model guesses, and rejects empty context');

const beforeExtensionFixture=vm.runInContext('({conversations,activeId})',context),storedBeforeExtensionFixture=stored.get('stellar.conversations.v1');
vm.runInContext(`conversations=[{id:'extension-fixture',title:'Current',updated:1000,messages:[{id:'existing-user',role:'user',text:'Existing'}]}];activeId='extension-fixture';mergeChats({conversations:[{id:'extension-fixture',title:'Current',updated:1,messages:[{id:'extension-event',role:'assistant',text:'Saved',externalArchive:true,items:['a'.repeat(32)]}]}]});`,context);
assert.equal(vm.runInContext('currentChat().messages.length',context),2);
vm.runInContext(`mergeChats({conversations:[{id:'extension-fixture',title:'Current',updated:1,messages:[{id:'extension-event',role:'assistant',text:'Saved',externalArchive:true,items:['a'.repeat(32)]}]}]});`,context);
assert.equal(vm.runInContext('currentChat().messages.length',context),2);
assert(vm.runInContext("externalArchiveCard('a'.repeat(32))",context).includes('class="source"'));
const previousReceiptItems=vm.runInContext('allItems',context);
const previousHistoryLoaded=vm.runInContext('historyLoaded',context);
vm.runInContext(`historyLoaded=true;allItems=[{id:'a'.repeat(32),title:'测试预约',kind:'file',category:'测试',state:'saved',summary:''}];
currentChat().messages.push({id:'mobile-fixture',role:'assistant',text:'这份手机资料已存在，可直接查看。',externalArchive:true,items:['a'.repeat(32)]});
allItems[0].summary_progress={active:true,operation:'summary',stage:'queued'};renderChat(false)`,context);
assert(elements.get('#messages').innerHTML.includes('<span class="archive-status">排队中</span>'));
vm.runInContext("allItems[0].summary_progress.stage='waiting_model';renderChat(false)",context);
assert(elements.get('#messages').innerHTML.includes('<span class="archive-status">正在整理</span>'));
vm.runInContext("allItems[0].summary_progress.active=false;allItems[0].state='ready';allItems[0].summary='预约摘要示例';renderChat(false)",context);
assert(elements.get('#messages').innerHTML.includes('<span class="archive-status">已整理</span>'));
assert.equal(elements.get('#messages').innerHTML.split('预约摘要示例').length-1,1);
context.previousReceiptItems=previousReceiptItems;context.previousHistoryLoaded=previousHistoryLoaded;vm.runInContext('allItems=previousReceiptItems;historyLoaded=previousHistoryLoaded',context);
context.beforeExtensionFixture=beforeExtensionFixture;vm.runInContext('conversations=beforeExtensionFixture.conversations;activeId=beforeExtensionFixture.activeId',context);stored.set('stellar.conversations.v1',storedBeforeExtensionFixture);
console.log('PASS: external capture receipt survives newer local chat and merges once as compact card');

for(const pathCase of ['/tmp/Project','Design docs\n/tmp/Project folder','文档：C:\\Users\\me\\Documents']){
 context.pathCase=pathCase;assert.equal(vm.runInContext('resolveInputMode(pathCase,"auto",false,true)',context),'note');
}
for(const pathQuestion of ['这个文件夹是什么？\n/tmp/Project','比较这些文件\n/tmp/Project','https://example.com/path']){
 context.pathQuestion=pathQuestion;assert.equal(vm.runInContext('StellarLocalPaths.note(pathQuestion)',context),null);
}
console.log('PASS: local path bookmarks take precedence over follow-up chat, preserve explicit questions and ignore web URLs');

// A stale desktop snapshot must still pick up a new phone question/answer pair.
const previousSharedConversations=vm.runInContext("conversations",context);
context.phoneRemote={conversations:[{id:'shared-phone',title:'Shared',updated:2,messages:[
 {id:'phone-user',role:'user',text:'Phone continuation',mobileRequestId:'client-request'},
 {id:'phone-answer',role:'assistant',text:'Saved on desktop',requestId:'f'.repeat(32),requestState:'done',questionId:'phone-user',requestVersion:2}
]}]};
vm.runInContext('conversations=[{id:"shared-phone",title:"Local title",updated:9999999999999,messages:[]}];mergeQuestionMessages(phoneRemote);mergeQuestionMessages(phoneRemote)',context);
assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(conversations[0].messages.map(m=>m.id))',context)),['phone-user','phone-answer']);
assert.equal(vm.runInContext('conversations[0].messages[1].text',context),'Saved on desktop');
context.previousSharedConversations=previousSharedConversations;vm.runInContext('conversations=previousSharedConversations',context);

// Compare phone context extraction with the existing desktop rules directly.
const childProcess=require('child_process');
const python=fs.existsSync('.venv/bin/python')?'.venv/bin/python':process.platform==='win32'?'python':'python3';
const basis={id:'basis-parity',messages:[
 {id:'q0',role:'user',text:'我的课表',knowledgeQuestion:true},
 {id:'a0',role:'assistant',text:'周二有课。[1]',sources:[{number:1,item_id:'a'.repeat(32)}]},
 {id:'condition',role:'user',text:'以后请用中文回答',knowledgeQuestion:true},
 {id:'ack',role:'assistant',text:'好的',sources:[]},
 ...Array.from({length:8},(_,i)=>[{id:'q'+(i+1),role:'user',text:'后续问题'+i,knowledgeQuestion:true},{id:'a'+(i+1),role:'assistant',text:'普通回复',sources:[]}]).flat(),
 {id:'current',role:'user',text:'接着说',knowledgeQuestion:true}
],contextEdits:{condition:'以后请使用简体中文回答'}};
for(const modifications of [{},{contextIgnored:['condition']},{contextReset:'ack'}]){
 const chat={...basis,...modifications};context.contextParity=chat;
 const desktop=JSON.parse(vm.runInContext('JSON.stringify([knowledgeHistory(contextParity,contextParity.messages.at(-1)),rememberedContext(contextParity,contextParity.messages.at(-1)).map(({statement,source_ids})=>({statement,source_ids}))])',context));
 const phone=JSON.parse(childProcess.execFileSync(python,['-c','import json,sys;from secretary.shared_chat import context;c=json.load(sys.stdin);print(json.dumps(context(c,len(c["messages"])-1)))'],{input:JSON.stringify(chat),encoding:'utf8'}));
 assert.deepEqual(phone,desktop);
}
console.log('PASS: cross-device message preservation and identical mobile/desktop conversation context');
