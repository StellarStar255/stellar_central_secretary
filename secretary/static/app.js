const {t,ui}=globalThis.StellarI18n;
/* Local, escaped rendering only: archived HTML is never inserted as markup. */
const readerEscape = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const bareWebUrl=/https?:\/\/[^\s<>"`，。；！？、：【】《》（）「」“”]+/gi;
function webLink(candidate){
 let url=candidate.replace(/[.,;:!?']+$/,'');
 // Peel prose wrappers from the outside in, preserving balanced URL delimiters.
 if(/[)\]]$/.test(url)){
  const excess={')':0,']':0};
  for(const char of url){
   if(char==='(')excess[')']--;
   else if(char==='[')excess[']']--;
   else if(char===')'||char===']')excess[char]++;
  }
  let end=url.length;
  while(excess[url[end-1]]>0){excess[url[end-1]]--;end--}
  url=url.slice(0,end);
 }
 try{new URL(url)}catch{return readerEscape(candidate)}
 const escaped=readerEscape(url);
 return '<a target="_blank" rel="noopener noreferrer" href="'+escaped+'">'+escaped+'</a>'+readerEscape(candidate.slice(url.length));
}
function plainTextLinks(text){
 let html='',offset=0;
 for(const match of text.matchAll(bareWebUrl)){
  html+=readerEscape(text.slice(offset,match.index))+webLink(match[0]);
  offset=match.index+match[0].length;
 }
 return html+readerEscape(text.slice(offset));
}
const inlineMarkdown=/(`[^`\n]+`|\*\*[^*\n]+\*\*|(?<!\w)__[^_\n]+__(?!\w)|(?<!\*)\*(?![\s*])[^*\n]*?(?<!\s)\*(?!\*)|(?<![\w_])_(?![\s_])[^_\n]*?(?<!\s)_(?![\w_])|~~[^~\n]+~~|\[[^\]\n]+\]\(https?:\/\/(?:[^\s()]|\([^\s()]*\))+\))/g;
const inlineTokens=new RegExp(inlineMarkdown.source+"|"+bareWebUrl.source,"gi");
function readerInline(text){
 let html='',offset=0;
 for(const match of text.matchAll(inlineTokens)){
  html+=readerEscape(text.slice(offset,match.index));const token=match[0];
  if(/^https?:/i.test(token))html+=webLink(token);
  else if(token.startsWith('`'))html+='<code>'+readerEscape(token.slice(1,-1))+'</code>';
  else if(token.startsWith('**')||token.startsWith('__'))html+='<strong>'+plainTextLinks(token.slice(2,-2))+'</strong>';
  else if(token.startsWith('~~'))html+='<del>'+plainTextLinks(token.slice(2,-2))+'</del>';
  else if(token.startsWith('*')||token.startsWith('_'))html+='<em>'+plainTextLinks(token.slice(1,-1))+'</em>';
  else{const split=token.indexOf('](');html+='<a target="_blank" rel="noopener noreferrer" href="'+readerEscape(token.slice(split+2,-1))+'">'+readerEscape(token.slice(1,split))+'</a>'}
  offset=match.index+token.length;
 }
 return html+readerEscape(text.slice(offset));
}
function readerChart(raw){
 try{
  if(raw.length>160000)throw Error('size');
  const chart=JSON.parse(raw),tags=new Set(['svg','g','path','line','polyline','polygon','rect','circle','ellipse','text','tspan']);
  const attrs=new Set(['viewBox','width','height','x','y','x1','x2','y1','y2','cx','cy','r','rx','ry','d','points','transform','fill','stroke','stroke-width','stroke-dasharray','opacity','fill-opacity','stroke-opacity','text-anchor','dominant-baseline','font-size','font-weight','dx','dy']);
  const color=value=>typeof value==='string'&&/^(?:#[a-f\d]{3,8}|(?:rgba?|hsla?|oklch|oklab|lab|lch|color)\([a-z\d.,%+\/\s-]+\)|[a-z]+)$/i.test(value)?value:'white';
  let count=0;
  const draw=(node,depth=0)=>{
   if(!node||!tags.has(node.tag)||++count>1500||depth>40)throw Error('shape');
   let properties='';
   for(const [key,value] of Object.entries(node.attrs||{})){
    if(!attrs.has(key)||!['string','number'].includes(typeof value)||String(value).length>50000||/url\s*\(|javascript:|data:|[<>]/i.test(String(value)))continue;
    properties+=' '+key+'="'+readerEscape(value)+'"';
   }
   return '<'+node.tag+properties+'>'+readerEscape(node.text||'')+(node.children||[]).map(n=>draw(n,depth+1)).join('')+'</'+node.tag+'>';
  };
  if(chart.version!==1||chart.tree?.tag!=='svg')throw Error('version');
  const view=String(chart.tree.attrs?.viewBox||'').trim().split(/[ ,]+/).map(Number);
  if(view.length!==4||!view.every(Number.isFinite)||view[2]<=0||view[3]<=0||view.some(v=>Math.abs(v)>10000))throw Error('bounds');
  chart.tree.children=[{tag:'rect',attrs:{x:view[0],y:view[1],width:view[2],height:view[3],fill:color(chart.background)},children:[]},...(chart.tree.children||[])];
  const legend=(Array.isArray(chart.legend)?chart.legend:[]).slice(0,50).filter(item=>item&&typeof item.label==='string').map(item=>'<span><svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><circle cx="6" cy="6" r="5" fill="'+readerEscape(color(item.color))+'"></circle></svg>'+readerEscape(item.label.slice(0,200))+'</span>').join('');
  return '<figure class="reader-chart">'+(typeof chart.title==='string'&&chart.title?'<div class="reader-chart-title">'+readerEscape(chart.title.slice(0,300))+'</div>':'')+t('<div class="reader-chart-scroll" role="img" aria-label="归档图表快照">')+draw(chart.tree)+'</div>'+(legend?'<div class="reader-chart-legend">'+legend+'</div>':'')+(typeof chart.dataText==='string'&&chart.dataText?t('<details class="reader-chart-data"><summary>查看图表数据与说明</summary><pre>')+readerEscape(chart.dataText.slice(0,60000))+'</pre></details>':'')+t('<figcaption>图表快照 · 悬浮提示和交互请打开原链接查看</figcaption></figure>');
 }catch{return t('<p class="reader-chart-unavailable">图表快照无法显示，请打开原链接查看。</p>')}
}
function readerTable(rows){
 const width=rows.reduce((max,row)=>Math.max(max,row.length),0);
 const cell=value=>readerInline(String(value||'').replace(/&#124;|\\\|/g,'|'));
 return t('<div class="reader-table-scroll" role="region" aria-label="数据表格" tabindex="0"><table><thead><tr>')+Array.from({length:width},(_,i)=>'<th scope="col">'+cell(rows[0][i])+'</th>').join('')+'</tr></thead><tbody>'+rows.slice(1).map(row=>'<tr>'+Array.from({length:width},(_,i)=>'<td>'+cell(row[i])+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
}
function readPipeTable(lines,start){
 const header=lines[start],rule=lines[start+1];
 if(!header.includes('|')||!rule?.includes('|')||!/^\s*\|?\s*:?-{3}/.test(rule))return null;
 const cells=line=>line.trim().replace(/^\|/,'').replace(/(?<!\\)\|$/,'').split(/(?<!\\)\|/).map(value=>value.trim());
 const columns=cells(header),separator=cells(rule);
 if(columns.length<1||columns.length!==separator.length||!separator.every(value=>/^:?-{3,}:?$/.test(value)))return null;
 const rows=[columns];
 let end=start+1;
 while(lines[end+1]?.includes('|')){
  const row=cells(lines[end+1]);
  rows.push(row);end++;
 }
 return {end,html:readerTable(rows)};
}
function archiveTableMarkup(table,lines,start){
 const source=lines.slice(start,table.end+1).join('\n');
 return '<div class="archive-table">'+table.html+'<button type="button" class="secondary" data-copy-table="'+readerEscape(source)+'">'+readerEscape(t('复制 Markdown'))+'</button></div>';
}
function archiveReadingText(text,preserveFences=false){
 return '<div class="reader-prose archive-markdown">'+readerMarkdown(text,true,preserveFences)+'</div>';
}
function readerMarkdown(text,archived=false,preserveFences=false){
 const lines=text.replace(/\r\n?/g,'\n').split('\n');let html='',paragraph=[],list=null;
 const flushParagraph=()=>{if(paragraph.length){html+='<p>'+paragraph.map(readerInline).join('<br>')+'</p>';paragraph=[]}};
 const closeList=()=>{if(list){html+='</'+list+'>';list=null}};
 for(let i=0;i<lines.length;i++){
  const line=lines[i];
  const fence=line.match(/^ {0,3}(`{3,}|~{3,})/);
  if(fence){
   flushParagraph();closeList();const code=[];
   const closing=new RegExp('^ {0,3}'+fence[1][0]+'{'+fence[1].length+',}\\s*$');
   while(++i<lines.length&&!closing.test(lines[i]))code.push(lines[i]);
   if(preserveFences){
    const literal=[line,...code];
    if(i<lines.length)literal.push(lines[i]);
    html+='<pre class="source-verbatim">'+readerEscape(literal.join('\n'))+'</pre>';continue;
   }
   html+=line.trim()==='```stellar-chart'?readerChart(code.join('\n')):'<pre><code>'+readerEscape(code.join('\n'))+'</code></pre>';continue;
  }
  const table=readPipeTable(lines,i);
  if(table){
   flushParagraph();closeList();html+=archived?archiveTableMarkup(table,lines,i):table.html;i=table.end;continue;
  }
  if(line.includes('\t')&&lines[i+1]?.includes('\t')){
   flushParagraph();closeList();const rows=[line.trim().split('\t')];
   while(i+1<lines.length&&lines[i+1].includes('\t'))rows.push(lines[++i].trim().split('\t'));
   html+=readerTable(rows);continue;
  }
  if(!line.trim()){flushParagraph();closeList();continue}
  const heading=line.match(/^\s{0,3}(#{1,6})\s+(.+)$/);
  if(heading){flushParagraph();closeList();const level=Math.min(heading[1].length+1,6);html+=`<h${level}>${readerInline(heading[2])}</h${level}>`;continue}
  if(/^\s*(?:---+|\*\*\*+)\s*$/.test(line)){flushParagraph();closeList();html+='<hr>';continue}
  const bullet=line.match(/^\s*(?:([-*+])\s+|\d+[.．、)]\s+)(.+)$/);
  if(bullet){flushParagraph();const type=bullet[1]?'ul':'ol';if(list!==type){closeList();html+='<'+type+'>';list=type}html+='<li>'+readerInline(bullet[2])+'</li>';continue}
  if(/^\s*>\s?/.test(line)){flushParagraph();closeList();html+='<blockquote>'+readerInline(line.replace(/^\s*>\s?/,''))+'</blockquote>';continue}
  closeList();paragraph.push(line);
 }
 flushParagraph();closeList();return html;
}
function parseArchivedConversation(text){
 const turns=[];let current=null,fenced=false;
 for(const line of text.replace(/\r\n?/g,'\n').split('\n')){
  if(/^\s*```/.test(line))fenced=!fenced;
  const role=!fenced&&line.trim().match(/^(用户|你|User|Human|ChatGPT|Claude|助手|Assistant)[:：]\s*$/i);
  if(role){if(current)turns.push({...current,text:current.lines.join('\n').trim()});
   const user=/^(用户|你|user|human)$/i.test(role[1]);current={role:user?'user':'assistant',label:user?t('你'):/^claude$/i.test(role[1])?'Claude':/^chatgpt$/i.test(role[1])?'ChatGPT':t('助手'),lines:[]};
  }else if(current)current.lines.push(line);
  else if(line.trim())return [];
 }
 if(current)turns.push({...current,text:current.lines.join('\n').trim()});
 return turns.length>=2&&turns.some(t=>t.role==='user')&&turns.some(t=>t.role==='assistant')?turns:[];
}
// A saved summary can use any supported language, independently of the current UI.
function savedLabels(keys){
 const labels=new Set(keys);
 for(const catalogue of Object.values(globalThis.StellarTranslations||{})){
  for(const key of keys)if(catalogue[key])labels.add(catalogue[key].trim());
 }
 return [...labels];
}
const groupedSummaryLabels=savedLabels(['【组合资料概览】','【追加资料概览】','【图片概览】']);
const partialSummaryLabels=savedLabels([
 '【部分对话归档】仅概览已采集的片段。','【网页已加载内容归档】仅概览采集时可见的文字。',
 '【PDF 前 5 页概览】仅基于文件前 5 页可读取文字，未总结后续页面。','【PDF 开头概览】未取得页码信息，仅基于正文开头最多 2.4 万字符。',
 '【用户说明归档】仅根据用户提供的说明整理，尚未读取网页正文，不推断页面内容。'
]).concat(['【部分对话归档】','【网页已加载内容归档】','【PDF 前 5 页概览】','【PDF 开头概览】','【用户说明归档】','[Loaded webpage capture]']);
// Older archives retain the coverage notes originally written in their summary language.
partialSummaryLabels.push('Los números de página no estaban disponibles. Esto cubre hasta los primeros 24.000 caracteres.',
 '[PDF opening overview] Page numbers were unavailable. هذا يغطي الـ 24 ألف شخص');
const summaryLabels=partialSummaryLabels.concat(savedLabels(['【PDF 全文摘要】基于全部已提取文字分段整理。','【附用户说明】用户说明与网页正文分开提供。']),['【PDF 全文摘要】','【附用户说明】']);
const partialSummaryTags=new Set(savedLabels(['部分对话','网页片段','前部概览']));
function archiveSummaryText(value){
 const parts=value.trim().split(/\n\s*\n/);
 const scope=parts.length>1 && groupedSummaryLabels.some(label=>parts[0].startsWith(label))?parts.shift():'';
 const blocks=[];
 for(const paragraph of parts){
  if(paragraph.includes('\n') || /^[-*] /.test(paragraph)){blocks.push(readerMarkdown(paragraph));continue}
  // Old timetable summaries were saved as one paragraph. Keep each sentence and its qualifications together.
  const sentences=paragraph.match(/[^。！？]+[。！？]*|[。！？]+/g)||[];
  const day=/^(周[一二三四五六日天](?:(?:至|到)周?[一二三四五六日天])?)/;
  if(sentences.filter(sentence=>day.test(sentence.trim())).length>=2){
   let lastDay='';
   for(const sentence of sentences){
    const label=sentence.trim().match(day)?.[0];
    if(label && label!==lastDay)blocks.push('<h4>'+esc(label)+'</h4>');
    const body=label?sentence.trim().slice(label.length).trimStart():sentence;
    blocks.push('<p>'+esc(body)+'</p>');lastDay=label||'';
   }
  }else if(paragraph.length>180 && sentences.length>2){
   let group='';
   for(const sentence of sentences){
    if(group.length>=90){blocks.push('<p>'+esc(group)+'</p>');group=''}
    group+=sentence;
   }
   if(group)blocks.push('<p>'+esc(group)+'</p>');
  }else blocks.push('<p>'+esc(paragraph)+'</p>');
 }
 if(scope)blocks.push('<p class="summary-scope">'+esc(scope)+'</p>');
 return blocks.join('');
}
function renderArchivedBody(item){
 if(item.bundle_body)return StellarBundles.renderBody(item);
 if(item.kind==='file' && item.text && item.filename && !item.bundle_error && !item.filename.endsWith('.stellar.zip'))return StellarBundles.fileBody(item);
 const text=item.text||'',turns=item.kind==='file'||item.kind==='note'?[]:parseArchivedConversation(text);
 if(!turns.length)return ui`<h3>正文 <span class="muted">${text.length.toLocaleString()} 字符</span></h3><div class="detail-text archived-body">${archiveReadingText(text||t('还没有正文。点击「补充 / 编辑正文」，或使用浏览器采集扩展。'))}</div>`;
 return ui`<section class="archive-conversation archived-body" aria-label="已归档的对话"><div class="reader-heading"><h3>会话记录</h3><span>${turns.length} 条消息 · 点击角色可收起</span></div>${turns.map((turn,index)=>`<details class="reader-turn reader-${turn.role}" open><summary><span class="reader-avatar" aria-hidden="true">${turn.role==='user'?'<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="12" cy="8" r="3.2"/><path d="M5 21v-2a7 7 0 0 1 14 0v2"/></svg>':'✳'}</span><span>${readerEscape(turn.label)}</span><span class="reader-turn-number">${String(index+1).padStart(2,'0')}</span><span class="reader-chevron" aria-hidden="true">⌄</span></summary><div class="reader-message ${turn.role==='assistant'?'reader-prose':''}">${turn.role==='user'?archiveReadingText(turn.text):readerMarkdown(turn.text,true)}</div></details>`).join('')}<details class="reader-original"><summary>查看原始文本 · ${text.length.toLocaleString()} 字符</summary><div>${readerEscape(text)}</div></details></section>`;
}

const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const states = new Proxy({saved:'已归档，未总结',queued_capture:'等待读取',pending:'等待整理',processing:'正在整理',ready:'已整理',error:'待重试',needs_content:'待补正文',confirming_login:'正在准备读取',waiting_browser_close:'等待专用窗口退出',opening_browser:'正在打开浏览器',waiting_login:'等待你登录',reading:'正在读取正文'},{get:(values,key)=>t(values[key]||'')});
const captureActions=new Map();
let messageMarkup=new Map();
let supportsCapture=false;
let supportsWebCapture=false;
let latestStatus=null,lastUpdateState=null,uiLanguageRevision=0,languageChanging=false;
let backendRevision=0;
let libraryCategories=[],libraryTotal=0;let token='', allItems=[], selectedId='', detailVersion='', searchTimer, attachedFiles=[], sending=false;
let activeQuestion=null,sourceStates={},inputModeTouched=false,basisDraft=null;
const storageKey='stellar.conversations.v1';
let conversations=[], activeId='';
let renameChatTarget=null;
let sharedChatsReady=false,historyLoaded=false,sharedChatSaves=Promise.resolve();
try { const saved=JSON.parse(localStorage.getItem(storageKey)||'{}'); conversations=Array.isArray(saved.conversations)?saved.conversations:[];activeId=saved.activeId||''; } catch {}
const uid=()=>crypto.randomUUID();
function currentChat(){return conversations.find(c=>c.id===activeId)}
function writeLocalChats(){if(globalThis.StellarArchiveActions)conversations=StellarArchiveActions.clean(conversations);if(!conversations.some(chat=>chat.id===activeId))activeId='';try{localStorage.setItem(storageKey,JSON.stringify({conversations,activeId},(key,value)=>key==='questionProgress'?undefined:value))}catch{toast(t('本机对话记录存储空间已满；归档资料仍保存在知识库中。'))}}
function saveChats(){writeLocalChats();if(sharedChatsReady){const snapshot=JSON.parse(JSON.stringify({conversations,activeId},(key,value)=>key==='questionProgress'?undefined:value));sharedChatSaves=sharedChatSaves.then(async()=>{const saved=await api('/api/conversations',snapshot);mergeQuestionMessages(saved);writeLocalChats()}).catch(e=>toast(t('对话同步未完成：')+e.message))}}
function mergeChats(remote){globalThis.StellarArchiveActions?.accept(remote);if(globalThis.StellarArchiveActions)conversations=StellarArchiveActions.clean(conversations);const merged=new Map((remote.conversations||[]).map(c=>[c.id,c]));for(const chat of conversations){if(!merged.has(chat.id)||(chat.updated||0)>=(merged.get(chat.id).updated||0))merged.set(chat.id,chat)}conversations=[...merged.values()].sort((a,b)=>(b.updated||0)-(a.updated||0));mergeQuestionMessages(remote);writeLocalChats()}
function mergeQuestionMessages(remote){
 const fields=['text','sources','catalog','timings','answerEvidence','retrievalNotice','localReply','pending','error','retryable','requestId','requestState','questionId','requestVersion','requestApproval'];
 for(const saved of remote.conversations||[]){
  const local=conversations.find(c=>c.id===saved.id);if(!local)continue;
  if(saved.titleCustom&&(saved.titleVersion||0)>=(local.titleVersion||0)){for(const field of ['title','titleCustom','titleVersion'])local[field]=saved[field]}
  for(const message of saved.messages||[]){
   if(message.externalArchive&&!local.messages.some(m=>m.id===message.id)){local.messages.push(message);continue}
   if(!message.requestId)continue;
   let target=local.messages.find(m=>m.id===message.id);
   if(!target){
    const question=saved.messages.find(m=>m.id===message.questionId&&m.role==='user');
    if(question?.mobileRequestId){if(!local.messages.some(m=>m.id===question.id))local.messages.push(question);local.messages.push(message);continue}
   }
   if(!target||(target.requestVersion||0)>(message.requestVersion||0))continue;
   if(activeQuestion?.messageId===message.id&&activeQuestion.id!==message.requestId)continue;
   for(const field of fields){if(field in message)target[field]=message[field];else delete target[field]}
  }
 }
}
async function loadSharedChats(){const remote=await api('/api/conversations');if(!conversations.length&&!activeId)activeId=remote.activeId||'';mergeChats(remote);const saved=await api('/api/conversations',{conversations,activeId});mergeChats(saved);sharedChatsReady=true;historyLoaded=true;writeLocalChats();if(!inputModeTouched)restoreInputMode()}
async function pullSharedChats(){if(!sharedChatsReady||sending)return;await sharedChatSaves;const remote=await api('/api/conversations');if(!activeId)activeId=remote.activeId||'';mergeChats(remote)}
async function switchInterface(mode){if(sending){toast(t('请等待当前消息处理完成后再切换'));return}await sharedChatSaves;await api('/api/conversations',{conversations,activeId});await api('/api/interface',{mode});toast(mode==='desktop'?t('正在打开桌面窗口'):t('正在打开网页模式'))}
$('#interface-toggle').onclick=()=>busy($('#interface-toggle'),()=>switchInterface((globalThis.__stellarDesktop===true||(globalThis.location?.search||'').includes('desktop=1'))?'browser':'desktop'));

function toast(message){const host=[...document.querySelectorAll('dialog[open]')].at(-1)||document.body;host.append($('#toast'));$('#toast').textContent=message;$('#toast').classList.add('show');clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('#toast').classList.remove('show'),4200)}
async function api(path,body,retry=true,companyRetry=true){
 const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),['/api/mobile/relay','/api/library/export','/api/library/suggest','/api/ask','/api/memory/test','/api/semantic/test','/api/model-api/test','/api/model-connection/test','/api/capture-connection/test','/api/library-location/check','/api/library-location','/api/update/check','/api/directory-picker'].includes(path)?300000:path==='/api/ingest'||path.startsWith('/api/federation/')||path.startsWith('/api/storage/')||path.startsWith('/api/backups/')||path.endsWith('/pdf-read')||path.endsWith('/additions')||path==='/api/update/install'?300000:12000);
 let response;
 try{response=await fetch(path,body===undefined?{signal:controller.signal}:{method:'POST',headers:{'Content-Type':'application/json','X-Knowledge-Token':token},body:JSON.stringify(body),signal:controller.signal})}
 catch(e){throw Error(e.name==='AbortError'?t('本地服务响应超时，请检查程序是否仍在运行。'):e instanceof TypeError||/Failed to fetch|NetworkError|Load failed/i.test(e.message)?t('本地服务连接中断，请重新启动程序后再试；若刚才正在保存，请先检查知识库，避免重复归档。'):e.message)}
 finally{clearTimeout(timer)}
 const data=await response.json();
 if(response.status===403&&body!==undefined&&retry){const status=await api('/api/status');token=status.token;return api(path,body,false,companyRetry)}
 if(response.status===409&&data.company_model&&body!==undefined&&companyRetry&&globalThis.StellarCompanyAI){if(await StellarCompanyAI.review(api,data.company_model))return api(path,body,retry,false);const error=Error(t('已取消模型调用，正文和已有资料保留。'));error.status=409;error.cancelledReview=true;throw error}
 if(!response.ok){const error=new Error(StellarI18n.message(data.error)||t('请求失败'));error.originalMessage=data.error;error.status=response.status;if(data.trashed_duplicate&&/^[a-f0-9]{32}$/.test(data.trashed_duplicate.id))error.trashedDuplicate=data.trashed_duplicate;throw error}return data;
}

async function busy(button,action,label=t('处理中…')){const old=button.textContent;button.disabled=true;button.textContent=label;try{return await action()}catch(e){toast(e.message)}finally{button.disabled=false;button.textContent=old}}
function displayCategory(value){return value==='未分类'?t('未分类'):value}
function date(value){return new Date(value).toLocaleDateString(StellarI18n.locale,{month:'short',day:'numeric'})}
function newChat(){activeId='';$('#archive-only').checked=false;if(['note','group','ask'].includes($('#input-mode').value))$('#input-mode').value='auto';for(const file of attachedFiles)releaseAttachment(file);attachedFiles=[];$('#message-input').value='';resizeInput();renderAttachments();renderChat();renderSidebar();saveChats();$('#message-input').focus()}
function displayChatTitle(chat){
 if(chat.titleCustom)return chat.title;
 const first=(chat.messages||[]).find(m=>m.role==='user');
 const raw=String(first?.text||chat.title||'').trim();
 if(!/^https?:\/\/\S+$/.test(raw))return chat.title;
 try{const url=new URL(raw);const ids=(chat.messages||[]).flatMap(m=>m.items||[]);const item=allItems.find(i=>ids.includes(i.id)&&i.title&&!/^https?:\/\//i.test(i.title));
  if(item)return item.title;
  const host=url.hostname.replace(/^www\./,'');return /^(chatgpt\.com|chat\.openai\.com)$/.test(host)?t('ChatGPT 对话'):host==='claude.ai'?t('Claude 对话'):host+' · '+t('网页');
 }catch{return chat.title}
}
function openChatRename(id){
 const chat=conversations.find(c=>c.id===id);if(!chat)return;
 renameChatTarget={id,expectedTitle:chat.title,saving:false};
 $('#chat-rename-input').value=displayChatTitle(chat);$('#chat-rename-error').textContent='';
 $('#chat-rename-dialog').showModal();$('#chat-rename-input').focus();$('#chat-rename-input').select();
}
function closeChatRename(){if(renameChatTarget?.saving)return;$('#chat-rename-dialog').close();renameChatTarget=null}
$('#chat-rename-close').onclick=closeChatRename;$('#chat-rename-cancel').onclick=closeChatRename;
$('#chat-rename-dialog').addEventListener('cancel',event=>{if(renameChatTarget?.saving)event.preventDefault();else renameChatTarget=null});
$('#chat-rename-form').onsubmit=async event=>{
 event.preventDefault();const target=renameChatTarget;if(!target||target.saving)return;
 const title=$('#chat-rename-input').value.trim();if(!title||title.length>100){$('#chat-rename-error').textContent=t('对话名称需为 1–100 个字符');return}
 target.saving=true;$('#chat-rename-save').disabled=true;$('#chat-rename-error').textContent='';
 try{await sharedChatSaves;const result=await api('/api/conversations/'+encodeURIComponent(target.id)+'/title',{title,expected_title:target.expectedTitle});
  const chat=conversations.find(c=>c.id===target.id);if(chat)Object.assign(chat,result.chat);
  writeLocalChats();renderSidebar();target.saving=false;closeChatRename();toast(t('对话名称已保存'));
 }catch(error){$('#chat-rename-error').textContent=error.message}
 finally{target.saving=false;$('#chat-rename-save').disabled=false}
};
const hiddenRecentKey='stellar.hidden-recent-items.v1';
let hiddenRecentItems=new Set();
try{const ids=JSON.parse(localStorage.getItem(hiddenRecentKey)||'[]');if(Array.isArray(ids))hiddenRecentItems=new Set(ids.filter(id=>typeof id==='string'))}catch{}
function hideRecentItem(id){
 const next=new Set(hiddenRecentItems);next.add(id);
 try{localStorage.setItem(hiddenRecentKey,JSON.stringify([...next]));hiddenRecentItems=next;renderSidebar();toast(t('已从最近归档隐藏，资料仍保留在知识库中。'))}catch{toast(t('无法保存隐藏状态，请稍后重试。'))}
}
let lastChatClick={id:'',at:0};
let sidebarChatsMarkup='',sidebarRecentMarkup='';
function renderSidebar(){
 const chats=$('#conversations'),recent=$('#recent-items');
 const chatMarkup=(historyLoaded?conversations:[]).map(c=>`<div class="conversation-row ${c.id===activeId?'active':''}"><button class="conversation ${c.id===activeId?'active':''}" data-chat="${esc(c.id)}" title="${esc(displayChatTitle(c))}">${esc(displayChatTitle(c))}</button><button class="chat-rename" data-rename-chat="${esc(c.id)}" title="${esc(t('重命名对话'))}" aria-label="${esc(t('重命名对话'))}">✎</button></div>`).join('');
 if(chatMarkup!==sidebarChatsMarkup){
 sidebarChatsMarkup=chatMarkup;chats.innerHTML=chatMarkup;
 chats.querySelectorAll('[data-chat]').forEach(b=>{b.onclick=()=>{const now=Date.now(),double=lastChatClick.id===b.dataset.chat&&now-lastChatClick.at<400;lastChatClick={id:b.dataset.chat,at:now};if(double){lastChatClick.at=0;openChatRename(b.dataset.chat);return}if(activeId===b.dataset.chat)return;activeId=b.dataset.chat;restoreInputMode();saveChats();renderChat();renderSidebar();document.body.classList.remove('mobile-sidebar');void refresh().catch(error=>toast(error.message))}});
 chats.querySelectorAll('[data-rename-chat]').forEach(b=>b.onclick=()=>openChatRename(b.dataset.renameChat));
 }
 const recentMarkup=allItems.filter(i=>!hiddenRecentItems.has(i.id)).slice(0,6).map(i=>`<div class="recent-row"><button class="recent-item" data-id="${esc(i.id)}" title="${esc(i.title)}"><span>${i.kind==='link'?'↗':i.kind==='file'?'▧':'✎'}</span>${esc(i.title)}</button><button class="recent-dismiss" data-hide-recent="${esc(i.id)}" title="${esc(t('从最近归档隐藏'))}" aria-label="${esc(t('从最近归档隐藏'))} · ${esc(i.title)}">×</button></div>`).join('');
 if(recentMarkup!==sidebarRecentMarkup){
 sidebarRecentMarkup=recentMarkup;recent.innerHTML=recentMarkup;
 recent.querySelectorAll('[data-hide-recent]').forEach(button=>button.onclick=event=>{event.stopPropagation();hideRecentItem(button.dataset.hideRecent)});
 }
 bindDetails(recent);
}
function originalLink(item){try{const url=new URL(item?.custom_url||item?.url||'');return ['http:','https:'].includes(url.protocol)&&!url.username&&!url.password?url.href:''}catch{return ''}}
function sourceCard(source){
 const current=allItems.find(item=>item.id===source.item_id);
 const state=sourceStates[source.item_id],unavailable=state&&state.state!=='available';
 const changed=source.revision&&(state?.revision||current?.updated)&&source.revision!==(state?.revision||current?.updated);
 const url=unavailable?'':originalLink(current||source);
 const attrs=`data-id="${esc(source.item_id)}"${unavailable?` data-source-state="${esc(state.state)}"`:''}${source.text?` data-source-snippet="${esc(source.text.slice(0,4000))}"`:''}${source.origin?.name||source.origin?.page?` data-source-origin="${esc(JSON.stringify(source.origin))}"`:''}`;
 const title=`[${source.number}] ${source.title}${source.origin?.name?` · ${source.origin.name}${source.origin.page?` · p.${source.origin.page}`:''}`:''}`;
 const snippet=String(source.text||'').replace(/\s+/g,' ').trim();
 return `<div class="source-card"><button class="source" ${attrs} aria-label="${esc(t('查看资料'))}: ${esc(title)}"><span class="source-title">${esc(title)}</span>${snippet?`<span class="source-quote">${esc(snippet.slice(0,100))}${snippet.length>100?'…':''}</span>`:''}</button><div class="source-actions"><button class="source-view" ${attrs} aria-label="${esc(t('查看资料'))}: ${esc(title)}">${esc(t('查看资料'))}</button>${unavailable||changed?`<small class="source-changed">${esc(t(unavailable?(state.state==='trashed'?'已移入回收站':'资料已删除'):'资料已更新'))}</small>`:''}${url?`<span aria-hidden="true">·</span><a class="source-original" data-original-id="${esc(source.item_id)}" aria-label="${esc(t('原链接'))}: ${esc(title)}" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(t('原链接'))} ↗</a>`:''}</div></div>`;
}
function bindInlineCitations(chat){
 for(const article of $('#messages').querySelectorAll('[data-message]')){
  const message=chat.messages.find(value=>value.id===article.dataset.message),root=article.querySelector('.answer-prose');
  if(!root||!message)continue;
  const sources=new Map(answerSources(message).map(source=>[Number(source.number),source]));
  const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT),nodes=[];let node;
  while(node=walker.nextNode())if(!node.parentElement?.closest('a,button,code,pre,svg,math,script,style'))nodes.push(node);
  for(const textNode of nodes){
   const text=textNode.textContent,fragment=document.createDocumentFragment();let end=0,changed=false;
   for(const match of text.matchAll(/\[(\d{1,3})\]|【(\d{1,3})】/g)){
    const source=sources.get(Number(match[1]||match[2]));if(!source)continue;
    fragment.append(document.createTextNode(text.slice(end,match.index)));
    const button=document.createElement('button');button.type='button';button.className='inline-citation';button.textContent=match[0];button.dataset.id=source.item_id;
    button.setAttribute('aria-label',t('查看资料')+' ['+source.number+']: '+source.title);button.title=t('查看资料')+': '+source.title;
    if(source.text)button.dataset.sourceSnippet=source.text.slice(0,4000);
    if(source.origin?.name||source.origin?.page)button.dataset.sourceOrigin=JSON.stringify(source.origin);
    const state=sourceStates[source.item_id];if(state&&state.state!=='available')button.dataset.sourceState=state.state;
    fragment.append(button);end=match.index+match[0].length;changed=true;
   }
   if(changed){fragment.append(document.createTextNode(text.slice(end)));textNode.replaceWith(fragment)}
  }
 }
}
document.addEventListener('click',event=>{
 const copyTable=event.target.closest?.('[data-copy-table]');
 if(copyTable){
  if(!navigator.clipboard){toast(t('复制失败'));return}
  navigator.clipboard.writeText(copyTable.dataset.copyTable).then(()=>toast(t('已复制'))).catch(()=>toast(t('复制失败')));
  return;
 }
 const cancel=event.target.closest?.('[data-cancel-question]');
 if(cancel&&activeQuestion&&cancel.dataset.cancelQuestion===activeQuestion.id){
  const request=activeQuestion;if(request.cancelRequested)return;request.cancelRequested=true;
  cancel.disabled=true;cancel.textContent=t('正在停止…');
  void api('/api/ask/cancel',{progress_id:request.id}).catch(error=>{if(activeQuestion===request){request.cancelRequested=false;toast(error.message)}});
 }
 const link=event.target.closest?.('.source-original[data-original-id]');
 if(link?.dataset.originalId)void api('/api/items/'+link.dataset.originalId+'/view',{}).catch(()=>{});
});
function locateCitedPassage(button){
 const quote=button.dataset.sourceSnippet;if(!quote)return;
 const root=$('#detail-content'),walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT),nodes=[];let text='',node;
 while(node=walker.nextNode()){if(node.parentElement?.closest('button,textarea,input,script,style'))continue;nodes.push({node,start:text.length});text+=node.textContent}
 const needles=quote.split(/\n+/).map(s=>s.trim()).filter(s=>s.length>=12).sort((a,b)=>b.length-a.length).map(s=>s.slice(0,100));
 for(const needle of needles){
  const index=text.indexOf(needle);if(index<0)continue;
  const start=nodes.find(n=>n.start<=index&&n.start+n.node.length>index),end=nodes.find(n=>n.start<index+needle.length&&n.start+n.node.length>=index+needle.length);
  if(!start||!end)continue;
  const range=document.createRange();range.setStart(start.node,index-start.start);range.setEnd(end.node,index+needle.length-end.start);
  start.node.parentElement.scrollIntoView({block:'center'});
  if(globalThis.CSS?.highlights&&globalThis.Highlight)CSS.highlights.set('cited-passage',new Highlight(range));
  else if(start.node===end.node){const mark=document.createElement('mark');mark.dataset.citation='true';range.surroundContents(mark)}
  return;
 }
}
async function openLocalOriginal(item){
 const result=await api('/api/items/'+item.id+'/open-local-path',{path:item.local_path_target,open_file:true});
 toast(t(result.directory?'已打开本地文件夹':result.opened_file?'已打开本地文件':'已在文件夹中定位文件'));
}
async function openLibraryOriginal(item){
 if(!item)return;
 const path='/api/items/'+item.id,url=originalLink(item);
 if(!url&&item.local_path_target)return openLocalOriginal(item);
 if(url||item.original_file_action==='preview'){
  window.open(url||path+'/preview','_blank','noopener,noreferrer');
 }else if(item.original_file_action==='open'){
  const result=await api(path+'/editor/open',{});
  toast(t(result.conflict?'归档附件已更新，本机编辑文件仍保留，请先核对版本。':'已在默认程序中打开编辑副本'));
 }else return detail(item.id,true);
 void api(path+'/view',{}).catch(()=>{});
}
function bindDetails(container,items=allItems){container.querySelectorAll('[data-id]').forEach(button=>{
 if(button.dataset.sourceState){button.onclick=()=>toast(t(button.dataset.sourceState==='trashed'?'资料已移入回收站，可恢复后查看。':'资料已删除，无法打开原文。'));return}
 const inLibrary=container===$('#items');
 const show=()=>{const action=inLibrary&&globalThis.StellarLibraryPreview?.select;return (action?action(button.dataset.id):detail(button.dataset.id,true).then(()=>locateCitedPassage(button))).catch(error=>toast(error.message))};
 const item=items.find(item=>item.id===button.dataset.id);
 if(inLibrary&&button.classList.contains('library-row')){
  button.title=t(originalLink(item)?'单击查看资料；双击打开原始链接':item?.local_path_target?'单击查看资料；双击打开本地位置':item?.original_file_action?'单击预览资料；双击打开原件':'单击预览资料；双击打开完整资料');
  button.onclick=event=>{if(!(event?.detail>1))void show()};
  let opening=false;
  button.ondblclick=async event=>{
   event.preventDefault();event.stopPropagation();
   if(opening)return;opening=true;
   try{await openLibraryOriginal(libraryResults.find(result=>result.id===button.dataset.id))}
   catch(error){toast(error.message)}finally{opening=false}
  };
  return;
 }
 const linkedRow=container===$('#messages')&&(button.classList.contains('archive-card')||button.classList.contains('source'));
 const url=linkedRow||button.classList.contains('recent-item')?originalLink(item):'';
 const localTarget=item?.local_path_target;
 if(localTarget&&!url){
  let pending;button.title=t('单击查看资料；双击打开本地位置');
  button.onclick=event=>{clearTimeout(pending);if(!event?.detail){void show();return}if(event.detail>1)return;pending=setTimeout(()=>{if(button.isConnected)void show()},200)};
  let opening=false;
  button.ondblclick=async event=>{event.preventDefault();event.stopPropagation();clearTimeout(pending);if(opening)return;opening=true;try{await openLocalOriginal(item)}catch(error){toast(error.message)}finally{opening=false}};
  return;
 }

 let origin;try{origin=JSON.parse(button.dataset.sourceOrigin||'null')}catch{}
 if(origin?.page){button.onclick=()=>{const path='/api/items/'+button.dataset.id+(origin.batch_id?'/additions/'+origin.batch_id:'')+(origin.attachment_id?'/attachments/'+origin.attachment_id:'');StellarPDF.open(path,origin.name,origin.page)};return}
 if(!url){button.ondblclick=null;if(button.classList.contains('recent-item'))button.title=item?.title||'';button.onclick=show;return}
 let pending;
 button.title=t(button.classList.contains('source')?'双击打开原链接':'单击查看资料；双击打开原始链接');
 // Keep the first click from opening a modal over the second mouse click.
 button.onclick=event=>{clearTimeout(pending);if(!event?.detail){show();return}if(event.detail>1)return;pending=setTimeout(()=>{if(button.isConnected)show()},200)};
 button.ondblclick=event=>{event.preventDefault();event.stopPropagation();clearTimeout(pending);window.open(url,'_blank','noopener,noreferrer');void api('/api/items/'+button.dataset.id+'/view',{}).catch(()=>{})};
})}
function summaryProgress(item){
 const p=item?.summary_progress;if(!p)return '';
 const labels={queued:'排队中',reading_sources:'正在读取来源',preparing:'正在准备摘要',starting_model:'正在启动模型',waiting_model:'模型处理中',processing_result:'正在保存结果',done:'处理完成',saved:'已保存',error:'整理失败',stopped:'已停止',stopping:'正在停止',retrying_model:'正在分段重试'};
 return `<span>${esc(globalThis.StellarTasks?.segmentLabel?.(p)||t(labels[p.stage]||'正在整理'))} · ${esc(t('耗时'))} ${Math.round(p.elapsed_seconds)}s</span><small>${esc(t('等待/准备'))} ${Math.round(p.queue_seconds)}s · ${esc(t('模型阶段（含启动）'))} ${Math.round(p.model_seconds)}s</small>`;
}
function updateSummaryProgress(){
 document.querySelectorAll('[data-summary-id]').forEach(node=>{const html=summaryProgress(allItems.find(item=>item.id===node.dataset.summaryId));if(node.innerHTML!==html)node.innerHTML=html});
}
function externalArchiveCard(id){const item=allItems.find(i=>i.id===id);return ui`<div class="source-list"><button class="source" data-id="${id}"><strong>${esc(item?.title||t('查看归档资料'))}</strong><small>${esc(item?itemState(item):'')} · ${esc(t('查看资料'))}</small></button></div>`}
function archiveCard(id){const item=allItems.find(i=>i.id===id);if(!item)return ui`<button class="archive-card" data-id="${id}">查看归档资料</button>`;return ui`<button class="archive-card" data-id="${id}"><div class="archive-top"><span class="file-icon">${item.kind==='link'?'↗':item.kind==='file'?'▧':'✎'}</span><div><strong>${esc(item.title)}</strong><small>${esc(displayCategory(item.category))} · 查看资料与原件 ↗</small></div><span class="archive-status">${item.tags?.includes('部分对话')?t('部分对话 · '):''}${itemState(item)||''}</span></div>${item.summary?`<p class="archive-summary">${esc(item.summary)}</p>`:''}${item.summary_progress?`<div class="summary-progress" data-summary-id="${id}"></div>`:''}</button>${captureControls(item)}`}
function answerEvidence(message){
 const evidence=message.answerEvidence;
 if(!evidence||message.pending||message.role!=='assistant')return '';
 const kinds={local:'本地回复，未检索知识库。',general:'通用对话，未检索知识库。',archive:'直接读取已归档资料。',no_match:'没有找到相关正文。',catalog:'检索了资料目录。',material:'依据本次提交的资料。'};
 const conditions=Array.isArray(evidence.conditions)?evidence.conditions:[];
 const pages=Array.isArray(evidence.pdf_pages)?evidence.pdf_pages:[];
 const excerpts=evidence.kind==='material'&&!evidence.passage_count?[]:answerSources(message,true).filter(source=>typeof source?.text==='string'&&source.text);
 const list=(title,rows)=>rows.length?`<section><strong>${esc(t(title))}</strong><ul>${rows.map(row=>`<li>${row}</li>`).join('')}</ul></section>`:'';
 return `<details class="answer-evidence"><summary>${esc(t('本次使用的资料'))}</summary>
  ${kinds[evidence.kind]?`<p>${esc(t(kinds[evidence.kind]))}</p>`:''}
  ${evidence.passage_count>0?`<p>${esc(t('提供的资料片段'))} · ${Number(evidence.passage_count)}</p>`:''}
  ${evidence.history_turns>0?`<p>${esc(t('参考的对话轮次'))} · ${Number(evidence.history_turns)}</p>`:''}
  ${list('本次采用的对话条件',conditions.map(esc))}
  ${list('本次提供的 PDF 页码',pages.filter(page=>page?.name&&page?.pages).map(page=>esc(page.name+' · '+page.pages)))}
  ${list('回答引用的片段',excerpts.map(source=>`<strong>${esc('['+source.number+'] '+source.title)}</strong><blockquote>${esc(source.text.slice(0,600))}${source.text.length>600?'…':''}</blockquote>`))}
 </details>`;
}
function renderChat(scroll=true){
 if(globalThis.StellarArchiveActions)conversations=StellarArchiveActions.clean(conversations);
 const chat=historyLoaded?currentChat():null;const messages=chat?.messages||[];
 updateInputMode();renderConversationBasis(chat);
 const container=$('#chat-scroll');const atBottom=container.scrollHeight-container.scrollTop-container.clientHeight<120;
 $('#workspace').classList.toggle('empty',messages.length===0);
 const markup=messages.map(m=>`<article class="message ${m.role} ${m.pending?'pending':''} ${m.error?'error':''}" data-message="${esc(m.id)}">${m.role==='assistant'?'<div class="assistant-label"><span>✳</span>Secretary</div>':''}${m.files?.length?`<div class="user-files">${m.files.map(f=>`<span>▧ ${esc(f)}</span>`).join('')}</div>`:''}${m.images?.length&&globalThis.StellarBundles?StellarBundles.chatImages(m.images):''}${m.text?`<div class="message-body ${m.role==='assistant'&&!m.pending&&!m.error&&m.sources?.length?'answer-prose':''}">${m.role==='assistant'&&!m.pending&&!m.error&&m.sources?.length?readerMarkdown(m.text):plainTextLinks(m.text)}</div>`:''}${m.trashedDuplicate?`<div class="archive-recovery"><button class="secondary" data-restore-duplicate="${esc(m.id)}" ${m.restoringDuplicate?'disabled':''}>${esc(t('恢复原归档'))}</button></div>`:''}${noteActions(m)}${questionProgress(m)}${m.retrievalNotice?`<p class="muted">${esc(t(m.retrievalNotice))}</p>`:''}${(m.items||[]).map(m.externalArchive&&!m.id.startsWith('mobile-')?externalArchiveCard:archiveCard).join('')}${answerSources(m).length?`<div class="source-list">${answerSources(m).map(sourceCard).join('')}</div>`:''}${m.role==='assistant'&&!m.pending?ui`<div class="message-tools"><button data-copy="${esc(m.id)}">复制回答</button>${m.questionId&&(m.sources?.length||m.retryable)?`<button data-recheck="${esc(m.id)}">${esc(t(m.retryable?'重试回答':'重新核对'))}</button>`:''}</div>`:''}${catalogPager(m)}${answerEvidence(m)}${answerTiming(m)}</article>`);
 const list=$('#messages'),nextMarkup=new Map(messages.map((message,index)=>[message.id,markup[index]]));
 let changed=false;
 for(const node of [...list.children]){
  if(!nextMarkup.has(node.dataset.message)){node.remove();changed=true}
 }
 const existing=new Map([...list.children].map(node=>[node.dataset.message,node]));
 messages.forEach((message,index)=>{
  const node=existing.get(message.id),position=list.children[index];
  if(!node||messageMarkup.get(message.id)!==markup[index]){
   const evidenceOpen=node?.querySelector('.answer-evidence')?.open;
   if(node)node.remove();
   const target=list.children[index];
   if(target)target.insertAdjacentHTML('beforebegin',markup[index]);
   else list.insertAdjacentHTML('beforeend',markup[index]);
   if(evidenceOpen){const evidence=list.children[index]?.querySelector('.answer-evidence');if(evidence)evidence.open=true}
   changed=true;
  }else if(node!==position){
   list.insertBefore(node,position||null);changed=true;
  }
 });
 messageMarkup=nextMarkup;updateSummaryProgress();
 if(!changed)return;
 bindCatalogPages(chat);bindRechecks(chat);bindArchiveRecovery(chat);bindNoteActions(chat);bindInlineCitations(chat);bindDetails($('#messages'),[...allItems,...messages.flatMap(m=>answerSources(m).map(source=>({...source,id:source.item_id})))]);$('#messages').querySelectorAll('[data-copy]').forEach(b=>b.onclick=()=>{const message=messages.find(m=>m.id===b.dataset.copy);navigator.clipboard.writeText(message.text).then(()=>toast(t('已复制'))).catch(()=>toast(t('复制失败，请手动选择文字')))});
 if(scroll||atBottom)container.scrollTop=container.scrollHeight;
}
function addMessage(chat,role,text,extras={}){const message={id:uid(),role,text,createdAt:new Date().toISOString(),...extras};chat.messages.push(message);chat.updated=Date.now();saveChats();if(chat.id===activeId)renderChat();return message}
function updateMessage(chat,message,values){if(values.sources)values.sources=values.sources.map(source=>({...source,revision:source.revision||allItems.find(item=>item.id===source.item_id)?.updated||''}));const live=conversations.find(c=>c.id===chat.id),target=live?.messages.find(m=>m.id===message.id);if(!target)return;Object.assign(target,values);live.updated=Math.max(Date.now(),(live.updated||0)+1);saveChats();if(live.id===activeId)renderChat()}
let refreshPromise=null,refreshAgain=false,activeWork=false,lastHistoryPoll=0;
function refresh(){if(refreshPromise){refreshAgain=true;return refreshPromise}refreshPromise=(async()=>{do{refreshAgain=false;await refreshNow()}while(refreshAgain)})().finally(()=>{refreshPromise=null});return refreshPromise}
async function refreshNow(){
 const contentRevision=contentFontChanging?-1:contentFontRevision,fontRevision=fontSizeChanging?-1:fontSizeRevision,languageRevision=uiLanguageRevision;const languageStatus=await api('/api/status');globalThis.StellarStorage?.syncLibrary(languageStatus.data_dir,languageStatus.storage_revision);globalThis.StellarBackups?.sync(languageStatus.backup);consumeCompletionEvents(languageStatus);syncContentFontScale(languageStatus.settings,contentRevision);if(!fontSizeChanging&&fontRevision===fontSizeRevision)applyUIFontSize(languageStatus.settings.ui_font_size||14);activeWork=Object.values(languageStatus.runtime||{}).some(Boolean);const language=languageStatus.settings.ui_language||'zh';if(!languageChanging&&languageRevision===uiLanguageRevision&&language!==StellarI18n.language)await applyUILanguage(language);
 if(Date.now()-lastHistoryPoll>1500){lastHistoryPoll=Date.now();try{await pullSharedChats()}catch(e){sharedChatsReady=false;toast(t('对话同步未完成，知识库仍可使用：')+e.message)}}
 const referenced=[...new Set([selectedId,...captureActions.keys(),...(currentChat()?.messages||[]).slice(-200).flatMap(message=>[...(message.items||[]),...(message.sources||[]).map(source=>source.item_id)])].filter(Boolean))].slice(-1000);const dashboard=await api('/api/dashboard',{ids:referenced});libraryTotal=dashboard.total;libraryCategories=dashboard.categories;sourceStates=dashboard.source_states||{};allItems=dashboard.items.filter(item=>!globalThis.StellarArchiveActions?.isDeleted(item.id));
 for(const [id,action] of captureActions){
  const item=allItems.find(i=>i.id===id);
  if(action.accepted&&item?.state!=='waiting_login')captureActions.delete(id);
  else if(action.accepted&&Date.now()-action.at>30000){action.accepted=false;action.error=true;action.text=t('后台已收到确认，但 30 秒内未进入读取。可以再次确认；若仍停在此处，请停止任务后重试，已保存的浏览器登录状态会保留。')}
 }
 let changed=false;
 for(const chat of conversations.filter(chat=>chat.id===activeId))for(const m of chat.messages){
  if(m.role==='assistant'&&!m.pending&&m.archiveOnly&&m.items?.length&&m.items.every(id=>allItems.some(item=>item.id===id))){
   const text=m.items.map(id=>allItems.find(i=>i.id===id)).filter(Boolean).map(item=>archiveReply({item,created:!m.reusedItemIds?.includes(item.id),updated:false})).filter((v,i,a)=>a.indexOf(v)===i).join('\n\n');
   if(text&&text!==m.text){m.text=text;chat.updated=Date.now();changed=true}
  }
 }
 if(changed)saveChats();
 $('#count').textContent=libraryTotal;renderSidebar();renderChat(false);resumeQuestionJobs();
 const progress=$('#detail-content').querySelector('#detail-summary-progress');
 if(progress&&selectedId){
  const html=summaryProgress(allItems.find(i=>i.id===selectedId));
  if(progress.innerHTML!==html)progress.innerHTML=html;
 }
 if($('#library-dialog').open)await renderLibrary();
 if(canRefreshDetail(selectedId)){
  const item=allItems.find(i=>i.id===selectedId);
  if(item&&item.updated!==detailVersion)await detail(selectedId,false,true);
 }
}
function libraryPresentation(item){
 let summary=(item.summary||'').trim(),scope='';
 while(summaryLabels.some(label=>summary.startsWith(label))){
  const end=summary.indexOf('\n\n');
  scope+=(scope?'\n':'')+(end<0?summary:summary.slice(0,end));
  summary=end<0?'':summary.slice(end+2).trim();
 }
 const partial=scope.split('\n').some(line=>partialSummaryLabels.some(label=>line.startsWith(label)))||Boolean(item.tags?.some(tag=>partialSummaryTags.has(tag)));
 let source=item.filename||t('本机笔记');try{const link=originalLink(item);if(link)source=new URL(link).hostname}catch{}
 return {summary:summary||item.error_hint?.message||item.error||t('正文已保存，可随时查阅。'),scope,partial,source};
}
function highlightMatches(value){const text=String(value||''),words=[...new Set($('#search').value.trim().split(/\s+/).filter(Boolean))].slice(0,20).sort((a,b)=>b.length-a.length);if(!words.length)return esc(text);const pattern=new RegExp(words.map(word=>word.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|'),'giu');let html='',end=0;for(const match of text.matchAll(pattern)){html+=esc(text.slice(end,match.index))+'<mark>'+esc(match[0])+'</mark>';end=match.index+match[0].length}return html+esc(text.slice(end))}
function libraryRow(item){const view=libraryPresentation(item);return `<article class="library-result" data-result-id="${item.id}"><button class="library-row" data-id="${item.id}"><span class="file-icon">${item.kind==='file'?'▧':item.kind==='link'?'↗':'✎'}</span><div class="library-info"><strong>${highlightMatches(item.title)}</strong><div class="library-meta"><span>${esc(view.source)}</span><span>${esc(displayCategory(item.category))}</span>${view.partial?`<span class="coverage-badge" title="${esc(view.scope||t('仅整理了部分内容'))}">${t('部分内容')}</span>`:''}</div><p>${highlightMatches(item.search_snippet||view.summary)}</p></div><small class="library-state">${itemState(item)}<br>${date(item.created)}</small></button><div class="source-matches">${(item.source_matches||[]).map(hit=>`<button type="button" class="secondary" data-origin-item="${item.id}" data-source-snippet="${esc(hit.text)}" data-origin="${esc(JSON.stringify(hit.origin))}">${esc(hit.origin.name)}${hit.origin.page?' · p.'+hit.origin.page:''}</button>`).join('')}</div><div class="library-flags">${['favorite','pinned'].map(flag=>`<button class="secondary" data-flag="${flag}" data-item="${item.id}" data-active="${Boolean(item[flag])}" aria-pressed="${Boolean(item[flag])}" title="${t(flag==='favorite'?(item[flag]?'取消收藏':'收藏'):(item[flag]?'取消置顶':'置顶'))}">${t(flag==='favorite'?(item[flag]?'★ 已收藏':'☆ 收藏'):(item[flag]?'已置顶':'置顶'))}</button>`).join('')}</div>${view.scope||item.summary_progress?`<details class="library-extra"><summary>${t('采集与处理详情')}</summary>${view.scope?`<p>${esc(view.scope)}</p>`:''}${item.summary_progress?`<div class="summary-progress" data-summary-id="${item.id}"></div>`:''}</details>`:''}</article>`}
let libraryRequestRevision=0;let lastLibraryMarkup='',libraryOffset=0,libraryQueryKey='',libraryResults=[],lastRenderedLibraryKey='',lastRenderedLibraryOffset=0;
const libraryTagFilter=$('#library-tag-filter');
const libraryFacets={kind:$('#kind-filter'),category:$('#category-filter'),favorite:$('#favorite-filter'),state:$('#state-filter'),days:$('#date-filter'),tag:libraryTagFilter};
const topicMapPanel=$('#library-topic-map');
const topicMapBranches=$('#topic-map-branches');
const mapViewport=$('#map-viewport');
const mapTree=$('#map-tree');
const mapPeriod=$('#map-period');
const mapExpand=$('#topic-map-all');
const mapReview=$('#map-review');
let topicMapRevision=0,topicMapSignature='',mapZoom=1;
const expandedDomains=new Set();
const expandedTopics=new Set();

const mapSearch=$('#map-search');
const mapBack=$('#map-back');
let focusedDomain='',mapOrigin=null,searchOrigin=null,mapSearchTimer;
function mapPosition(){
 return {left:mapViewport.scrollLeft,top:mapViewport.scrollTop,zoom:mapZoom,
         domains:[...expandedDomains],topics:[...expandedTopics]};
}
async function restoreMap(position){
 if(!position)return;
 setMapReady(false);
 expandedDomains.clear();
 expandedTopics.clear();
 position.domains.forEach(value=>expandedDomains.add(value));
 position.topics.forEach(value=>expandedTopics.add(value));
 topicMapSignature='';
 const revision=topicMapRevision+1;
 await renderTopicMap(position.hit);
 if(revision!==topicMapRevision)return;
 setMapZoom(position.zoom);
 mapViewport.scrollTo(position.left,position.top);
}
function focusDomain(name,position){
 if(focusedDomain)return;
 setMapReady(false);
 mapOrigin={...position,query:mapSearch.value,hit:mapHits[hitIndex]};
 setMapZoom(1);
 focusedDomain=name;
 expandedDomains.add(name);
 mapBack.hidden=false;
 mapViewport.scrollTo(0,0);
 void renderTopicMap();
}
mapBack.onclick=async()=>{
 if(!await StellarDrafts.flush())return;
 if(focusedDomain&&mapOrigin.query){
  clearTimeout(mapSearchTimer);
  mapSearch.value=mapOrigin.query;
  focusedDomain='';
  await restoreMap(mapOrigin);
  mapOrigin=null;
  return;
 }
 if(mapSearch.value){
  mapSearch.value='';
  mapSearch.dispatchEvent(new Event('input'));
  return;
 }
 focusedDomain='';
 mapBack.hidden=true;
 await restoreMap(mapOrigin);
 mapOrigin=null;
};
const hitPageSize=60;
let mapHits=[],hitIndex=-1,hitStart=-1,visibleHits=new Map();
const hitBar=$('#map-hits');
function clearMapHits(){
 mapHits=[];
 hitIndex=hitStart=-1;
 visibleHits.clear();
 hitBar.hidden=true;
 $('#map-hit-count').textContent='';
}
function hitPage(start){
 let offset=0;
 const topics=[];
 for(const topic of mapData.topics){
  const first=offset;
  offset+=topic.items.length;
  if(offset<=start)continue;
  if(first>=start+hitPageSize)break;
  const items=topic.items.slice(Math.max(0,start-first),start+hitPageSize-first);
  topics.push({...topic,items,count:items.length});
 }
 return {...mapData,topics,total:Math.min(hitPageSize,mapHits.length-start)};
}
function drawHitPage(start){
 hitStart=start;
 const page=hitPage(start);
 drawDomains(page);
 highlightMapHits(mapSearch.value.trim());
 visibleHits=new Map([...topicMapBranches.querySelectorAll('.topic-map-item')].map(node=>[node.dataset.mapItem,node]));
 $('#map-pages').hidden=mapHits.length<=hitPageSize;
 $('#map-page-range').textContent=(start+1)+'–'+Math.min(mapHits.length,start+hitPageSize);
 $('#map-page-prev').disabled=!start;
 $('#map-page-next').disabled=start+hitPageSize>=mapHits.length;
}
function moveHit(step){
 if(!mapHits.length)return;
 visibleHits.get(mapHits[hitIndex])?.classList.remove('map-current');
 hitIndex=(hitIndex+step+mapHits.length)%mapHits.length;
 const start=Math.floor(hitIndex/hitPageSize)*hitPageSize;
 if(start!==hitStart)drawHitPage(start);
 const target=visibleHits.get(mapHits[hitIndex]),branch=target.closest('details');
 if(mapZoom<.95)setMapZoom(1);
 if(branch.parentElement.hidden)branch.closest('.map-domain').querySelector('.map-domain-button').click();
 branch.open=true;
 target.classList.add('map-current');
 $('#map-hit-count').textContent=(hitIndex+1)+' / '+mapHits.length;
 target.scrollIntoView({block:'center',inline:'center'});
}
function indexMapHits(previous=mapHits[hitIndex]){
 clearMapHits();
 mapHits=mapData.topics.flatMap(topic=>topic.items.map(item=>item.id));
 hitBar.hidden=false;
 hitIndex=mapHits.indexOf(previous);
 moveHit(hitIndex<0?1:0);
}
function highlightMapHits(query){
 const terms=query.split(/\s+/).sort((a,b)=>b.length-a.length);
 const pattern=new RegExp(terms.map(term=>term.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|'),'giu');
 for(const node of topicMapBranches.querySelectorAll('summary strong,.topic-map-tags button,.topic-map-item')){
  const value=node.textContent;
  let offset=0;
  const pieces=[];
  for(const match of value.matchAll(pattern)){
   const mark=document.createElement('mark');
   mark.textContent=match[0];
   pieces.push(value.slice(offset,match.index),mark);
   offset=match.index+match[0].length;
  }
  if(offset)node.replaceChildren(...pieces,value.slice(offset));
 }
}
$('#map-page-prev').onclick=()=>moveHit(hitStart-hitPageSize-hitIndex);
$('#map-page-next').onclick=()=>moveHit(hitStart+hitPageSize-hitIndex);
$('#map-prev').onclick=()=>moveHit(-1);
$('#map-next').onclick=()=>moveHit(1);
mapSearch.onkeydown=event=>{
 if(event.isComposing||!mapHits.length||!['Enter','ArrowUp','ArrowDown'].includes(event.key))return;
 event.preventDefault();
 event.stopPropagation();
 moveHit(event.key==='ArrowUp'||event.shiftKey?-1:1);
};
mapSearch.addEventListener('compositionstart',()=>{
 clearTimeout(mapSearchTimer);
 ++topicMapRevision;
});
mapSearch.addEventListener('compositionend',queueMapSearch);
mapSearch.oninput=queueMapSearch;
function queueMapSearch(event){
 setMapReady(false);
 clearMapHits();
 clearTimeout(mapSearchTimer);
 ++topicMapRevision;
 if(event.isComposing)return;
 if(!searchOrigin&&mapSearch.value)searchOrigin=mapPosition();
 mapBack.hidden=!mapSearch.value&&!focusedDomain;
 if(!mapSearch.value){
  const origin=searchOrigin;
  searchOrigin=null;
  if(focusedDomain&&mapOrigin.query){
   mapOrigin={...origin,query:''};
   expandedDomains.add(focusedDomain);
   void renderTopicMap();
   return;
  }
  if(origin)void restoreMap(origin);
  else void renderTopicMap();
  return;
 }
 mapSearchTimer=setTimeout(async()=>{
  setMapZoom(1);
  await renderTopicMap();
 },180);
}
function fitMap(){
 // Prefer a readable overview when full topic lists would shrink to a few pixels.
 for(const level of [1,.9,.8,.75,.7,.65,.6]){
  setMapZoom(level);
  if(mapViewport.scrollWidth<=mapViewport.clientWidth+1&&mapViewport.scrollHeight<=mapViewport.clientHeight+1)break;
 }
 mapViewport.scrollTo(0,0);
}
$('#map-fit').onclick=fitMap;

function setMapZoom(value){
 mapZoom=Math.max(.6,Math.min(2,Math.round(value*100)/100));
 mapTree.dataset.level=mapZoom<.75?'areas':mapZoom<.95?'topics':'details';
 syncMapExpand();
 mapTree.style.zoom=String(mapZoom);
 $('#map-reset').textContent=Math.round(mapZoom*100)+'%';
 $('#map-minus').disabled=mapZoom<=.6;
 $('#map-plus').disabled=mapZoom>=2;
 scheduleMapSave();
}
function zoomAt(value,x,y){
 const before=mapTree.getBoundingClientRect();
 const node=document.elementFromPoint(x,y)?.closest('.map-domain-button,summary,.topic-map-item,.topic-map-root');
 const anchor=node?.getBoundingClientRect()||before;
 const rx=(x-anchor.left)/anchor.width,ry=(y-anchor.top)/anchor.height;
 setMapZoom(value);
 const after=node?.getBoundingClientRect();
 const rect=after?.width?after:mapTree.getBoundingClientRect();
 const offsetX=after?.width?rx:(x-before.left)/before.width;
 const offsetY=after?.width?ry:(y-before.top)/before.height;
 mapViewport.scrollBy(rect.left+offsetX*rect.width-x,rect.top+offsetY*rect.height-y);
}
let mapPinchStart=null;
mapViewport.addEventListener('wheel',event=>{
 // Keep native two-axis scrolling and momentum. Chromium reports pinch as Ctrl+wheel.
 if(!(event.ctrlKey||event.metaKey)||!event.deltaY||event.target.closest('select,input'))return;
 event.preventDefault();
 if(mapPinchStart!==null)return;
 const step=event.deltaMode===0?Math.min(.2,Math.abs(event.deltaY)*.002):.1;
 zoomAt(mapZoom-Math.sign(event.deltaY)*Math.max(.01,step),event.clientX,event.clientY);
},{passive:false});
mapViewport.addEventListener('gesturestart',event=>{
 event.preventDefault();
 mapPinchStart=mapZoom;
},{passive:false});
mapViewport.addEventListener('gesturechange',event=>{
 event.preventDefault();
 if(mapPinchStart===null||!Number.isFinite(event.scale)||event.scale<=0)return;
 const rect=mapViewport.getBoundingClientRect();
 zoomAt(mapPinchStart*event.scale,event.clientX??rect.left+rect.width/2,event.clientY??rect.top+rect.height/2);
},{passive:false});
mapViewport.addEventListener('gestureend',event=>{
 event.preventDefault();
 mapPinchStart=null;
},{passive:false});
$('#library-dialog').addEventListener('close',()=>{mapPinchStart=null});

let mapStorageKey='',mapSaveTimer,restorePosition=null;
function loadMapPosition(id){
 if(!id||mapStorageKey==='stellar.map.'+id)return;
 mapStorageKey='stellar.map.'+id;
 let showMini=false;
 try{showMini=localStorage.getItem(mapStorageKey+'.mini')==='true'}catch{}
 setMiniVisible(showMini);
 try{
  const state=JSON.parse(localStorage.getItem(mapStorageKey));
  if(!state||![state.zoom,state.left,state.top].every(Number.isFinite))return;
  if(![state.domains,state.topics].every(values=>Array.isArray(values)&&values.every(value=>typeof value==='string')))return;
  expandedDomains.clear();
  expandedTopics.clear();
  state.domains.forEach(value=>expandedDomains.add(value));
  state.topics.forEach(value=>expandedTopics.add(value));
  restorePosition=state;
  setMapZoom(state.zoom);
 }catch{}
}
function saveMapPosition(){
 clearTimeout(mapSaveTimer);
 if(!mapStorageKey||restorePosition||!topicMapSignature||topicMapPanel.hidden||!$('#library-dialog').open)return;
 // A transient search or focus should not replace the saved overview.
 const state=mapOrigin?.query?searchOrigin:mapOrigin||searchOrigin;
 try{localStorage.setItem(mapStorageKey,JSON.stringify(state||mapPosition()))}catch{}
}
function scheduleMapSave(){
 clearTimeout(mapSaveTimer);
 mapSaveTimer=setTimeout(saveMapPosition,160);
}
mapViewport.addEventListener('scroll',scheduleMapSave);
globalThis.addEventListener?.('pagehide',saveMapPosition);
$('#library-dialog').addEventListener('cancel',saveMapPosition,true);
$('#library-dialog').addEventListener('submit',saveMapPosition,true);
$('#map-minus').onclick=()=>setMapZoom(mapZoom-.1);
$('#map-plus').onclick=()=>setMapZoom(mapZoom+.1);
$('#map-reset').onclick=()=>{
 setMapZoom(1);
 mapViewport.scrollTo(0,0);
};
function expandMapWindow(value){
 $('#library-dialog').classList.toggle('map-full',value);
 $('#map-full').setAttribute('aria-pressed',String(value));
 $('#map-full').textContent=t(value?'退出全屏':'全屏');
}
$('#map-full').onclick=()=>expandMapWindow(!$('#library-dialog').classList.contains('map-full'));
$('#library-dialog').addEventListener('cancel',event=>{
 if($('#library-dialog').classList.contains('map-full')){
  event.preventDefault();
  event.stopImmediatePropagation();
  expandMapWindow(false);
 }
},true);

// Draw the tree only on layout changes. Scrolling moves just the viewport outline.
const mini=$('#map-mini'),miniToggle=$('#map-mini-toggle');
function mapLeft(){
 return mapViewport.scrollLeft+(getComputedStyle(mapViewport).direction==='rtl'?mapViewport.scrollWidth-mapViewport.clientWidth:0);
}
function miniPosition(){
 if(mini.hidden||!mapViewport.clientWidth)return;
 const frame=mini.querySelector('span');
 const {scrollWidth:w,scrollHeight:h,clientWidth,clientHeight,scrollTop}=mapViewport;
 frame.style.left=100*mapLeft()/w+'%';
 frame.style.top=100*scrollTop/h+'%';
 frame.style.width=100*clientWidth/w+'%';
 frame.style.height=100*clientHeight/h+'%';
}
let miniFrame;
function refreshMini(){
 if(mini.hidden||miniFrame)return;
 miniFrame=requestAnimationFrame(()=>{
  miniFrame=null;
  if(mini.hidden||!mapViewport.clientWidth)return;
  const canvas=mini.querySelector('canvas'),ctx=canvas.getContext('2d');
  const x=canvas.width/mapViewport.scrollWidth,y=canvas.height/mapViewport.scrollHeight;
  const box=mapViewport.getBoundingClientRect(),left=box.left-mapLeft(),top=box.top-mapViewport.scrollTop;
  ctx.clearRect(0,0,canvas.width,canvas.height);
  for(const node of mapTree.querySelectorAll('.topic-map-root,.map-domain-button,.map-samples button,details')){
   const rect=node.getBoundingClientRect();
   if(!rect.width)continue;
   ctx.globalAlpha=node.matches('details,.map-samples button') ? .55 : 1;
   ctx.fillStyle=getComputedStyle(node).getPropertyValue('--branch')||getComputedStyle(node).backgroundColor;
   ctx.fillRect((rect.left-left)*x,(rect.top-top)*y,rect.width*x,Math.max(2,rect.height*y-1));
  }
  miniPosition();
 });
}
const miniObserver=new ResizeObserver(refreshMini);
miniObserver.observe(mapTree);
miniObserver.observe(mapViewport);
mapViewport.addEventListener('scroll',miniPosition);
function setMiniVisible(show){
 mini.hidden=!show;
 miniToggle.setAttribute('aria-pressed',String(show));
 refreshMini();
}
miniToggle.onclick=()=>{
 setMiniVisible(mini.hidden);
 if(mapStorageKey){
  try{localStorage.setItem(mapStorageKey+'.mini',String(!mini.hidden))}catch{}
 }
};
function jumpMini(event){
 const rect=mini.getBoundingClientRect();
 const dx=(event.clientX-rect.left)/rect.width*mapViewport.scrollWidth-mapViewport.clientWidth/2;
 const dy=(event.clientY-rect.top)/rect.height*mapViewport.scrollHeight-mapViewport.clientHeight/2;
 mapViewport.scrollBy(dx-mapLeft(),dy-mapViewport.scrollTop);
}
mini.onpointerdown=event=>{
 if(event.button!==0)return;
 mini.setPointerCapture(event.pointerId);
 jumpMini(event);
};
mini.onpointermove=event=>{if(mini.hasPointerCapture(event.pointerId))jumpMini(event)};

let pan=null;
mapViewport.onpointerdown=event=>{
 if(event.button!==0||event.pointerType==='touch'||event.target.closest('button,select,summary,input,a'))return;
 pan={id:event.pointerId,x:event.clientX,y:event.clientY,left:mapViewport.scrollLeft,top:mapViewport.scrollTop};
 mapViewport.setPointerCapture(event.pointerId);
 mapViewport.classList.add('panning');
};
mapViewport.onpointermove=event=>{
 if(pan?.id!==event.pointerId)return;
 mapViewport.scrollLeft=pan.left+pan.x-event.clientX;
 mapViewport.scrollTop=pan.top+pan.y-event.clientY;
};
mapViewport.onlostpointercapture=event=>{
 if(pan?.id!==event.pointerId)return;
 pan=null;
 mapViewport.classList.remove('panning');
};

let mapData=null,draggedTopic=null;
const manager=$('#map-manager');
function domainLabel(name){
 return mapData?.presets.includes(name)?t(name):name;
}
function domainOptions(select,names){
 select.replaceChildren(...names.map(name=>new Option(domainLabel(name),name)));
}
function setManagerMode(){
 const mode=$('#domain-mode').value;
 $('#domain-source').hidden=mode==='new'||mode==='apply';
 $('#domain-name').hidden=mode!=='new'&&mode!=='rename';
 $('#domain-target').hidden=mode!=='merge';
 $('#domain-ai').hidden=mode!=='apply';
 $('#domain-save').hidden=mode==='apply'&&!$('#domain-results').childElementCount;
 $('#domain-error').textContent='';
 domainOptions($('#domain-target'),mapData.domains.filter(name=>name!==$('#domain-source').value));
}
$('#domain-source').onchange=setManagerMode;
$('#domain-mode').onchange=setManagerMode;
$('#map-manage').onclick=async()=>{
 if(!mapData||!await StellarDrafts.flush())return;
 manager.dataset.revision=mapData.revision;
 domainOptions($('#domain-source'),mapData.domains);
 $('#domain-name').value='';
 manager.dataset.generation='';
 $('#domain-results').replaceChildren();
 $('#domain-mode').value='new';
 setManagerMode();
 manager.showModal();
};
$('#domain-generate').onclick=async()=>{
 const button=$('#domain-generate');
 button.disabled=true;
 const result=$('#domain-results');
 result.replaceChildren();
 $('#domain-save').hidden=true;
 $('#domain-error').textContent=t('正在处理…');
 const generation=String(Date.now());
 manager.dataset.generation=generation;
 try{
  const data=await api('/api/library/suggest',{revision:Number(manager.dataset.revision)});
  if(manager.dataset.generation!==generation||!manager.open)return;
  for(const suggestion of data.suggestions){
   const row=document.createElement('label');
   const check=document.createElement('input');
   check.type='checkbox';
   check.checked=true;
   check.value=suggestion.target;
   check.dataset.category=suggestion.category;
   row.append(check,suggestion.category+' · '+domainLabel(suggestion.source)+' → '+domainLabel(suggestion.target));
   result.append(row);
  }
  $('#domain-error').textContent=data.suggestions.length?'':t('暂无调整建议');
  $('#domain-save').hidden=!data.suggestions.length||$('#domain-mode').value!=='apply';
 }catch(error){$('#domain-error').textContent=error.message}
 finally{button.disabled=false}
};
$('#domain-save').onclick=async()=>{
 const action=$('#domain-mode').value;
 const source=$('#domain-source').value;
 const target=action==='merge'?$('#domain-target').value:$('#domain-name').value.trim();
 const changes=Object.fromEntries([...manager.querySelectorAll('input:checked')].map(node=>[node.dataset.category,node.value]));
 if(action==='merge'&&(!target||!confirm(t('合并领域')+' · '+domainLabel(source)+' → '+domainLabel(target)+'?')))return;
 const button=$('#domain-save');
 button.disabled=true;
 try{
  await api('/api/library/layout',{action,source,target,changes,revision:Number(manager.dataset.revision)});
  manager.close();
  if(focusedDomain===source&&['rename','merge'].includes(action))focusedDomain=target;
  await renderTopicMap();
 }catch(error){$('#domain-error').textContent=error.message}
 finally{button.disabled=false}
};
async function moveTopic(topic,domain){
 try{
  await api('/api/library/domain',{category:topic.category,domain,expected:topic.override});
  expandedDomains.add(domain||topic.automatic);
  expandedTopics.add(topic.category);
  await renderTopicMap();
  const current=[...topicMapBranches.querySelectorAll('details')].find(node=>node.dataset.category===topic.category);
  current?.querySelector('select').focus();
 }catch(error){
  toast(error.message);
  topicMapSignature='';
  await renderTopicMap();
 }
}
function draggableTopic(control,topic){
 control.draggable=true;
 control.ondragstart=event=>{
  draggedTopic=topic;
  event.dataTransfer.effectAllowed='move';
  event.dataTransfer.setData('text/plain',topic.category);
 };
 control.ondragend=()=>{
  draggedTopic=null;
  topicMapBranches.querySelectorAll('.map-drop').forEach(node=>node.classList.remove('map-drop'));
 };
}
function dropDomain(toggle,name){
 toggle.ondragover=event=>{
  if(!draggedTopic)return;
  event.preventDefault();
  toggle.classList.add('map-drop');
 };
 toggle.ondragleave=event=>{
  if(!toggle.contains(event.relatedTarget))toggle.classList.remove('map-drop');
 };
 toggle.ondrop=event=>{
  event.preventDefault();
  toggle.classList.remove('map-drop');
  const topic=draggedTopic;
  draggedTopic=null;
  if(topic&&(topic.override||topic.automatic)!==name)void moveTopic(topic,name);
 };
}

function exportMapData(data,complete){
 const groups=new Map();
 for(const topic of data.topics){
  const name=topic.override||topic.automatic;
  if(!groups.has(name)){
   groups.set(name,{name:domainLabel(name),count:0,topics:[],colorIndex:data.domains.indexOf(name)});
  }
  const group=groups.get(name);
  group.count+=topic.count;
  const open=expandedDomains.has(name);
  if(!complete&&(mapZoom<.75||(!open&&group.topics.length>=3)))continue;
  const showTitles=complete||(open&&mapZoom>=.95&&expandedTopics.has(topic.category));
  group.topics.push({
   name:displayCategory(topic.category),
   count:topic.count,
   items:showTitles?topic.items:[]
  });
 }
 return {total:data.total,groups:[...groups.values()].sort((a,b)=>b.count-a.count)};
}

let mapReady=false;
function setMapReady(ready){
 mapReady=ready;
 if(exportDialog.open&&!exporting)$('#map-scope').onchange();
}
function currentMapView(){
 if(!mapReady)return null;
 return hitStart<0?mapData:hitPage(hitStart);
}
const exportDialog=$('#map-export-dialog');
$('#map-export').onclick=()=>{
 $('#map-error').textContent='';
 $('#map-scope').value='current';
 $('#map-scope').onchange();
 exportDialog.showModal();
};
$('#map-scope').onchange=()=>{
 const empty=$('#map-scope').value==='current'&&!currentMapView()?.total;
 for(const format of ['png','pdf'])$('#map-'+format).disabled=empty;
};
const exportProgress=$('#map-progress');
let exporting;
$('#map-cancel').onclick=()=>exportDialog.close();
exportDialog.onclose=()=>exporting?.abort();
for(const format of ['png','pdf']){
 const control=$('#map-'+format);
 control.onclick=async()=>{
  if(exporting)return;
  exporting=new AbortController();
  const signal=exporting.signal,bar=exportProgress.querySelector('progress');
  let job,url;
  const complete=$('#map-scope').value==='complete';
  $('#map-scope').disabled=$('#map-pdf').disabled=$('#map-png').disabled=true;
  $('#map-error').textContent='';
  bar.removeAttribute('value');
  exportProgress.querySelector('span').textContent=t('处理中…');
  exportProgress.hidden=false;
  try{
   const source=complete?await api('/api/library/topics/complete'):currentMapView();
   if(signal.aborted)return;
   if(!source?.total)throw Error(t('知识库暂无资料。'));
   await StellarMapExport.render(exportMapData(source,complete),signal,async page=>{
    const result=await api('/api/library/export',{format,job,...page});
    job=result.job;
    url=result.url;
    bar.max=page.total;
    bar.value=page.page+1;
    exportProgress.querySelector('span').textContent=bar.value+' / '+bar.max;
   });
   if(signal.aborted||!exportDialog.open)return;
   exportDialog.close();
   const link=document.createElement('a');
   link.href=url;
   link.download='Knowledge-map.'+url.split('.').pop();
   document.body.append(link);
   link.click();
   link.remove();
  }catch(error){
   if(!signal.aborted)$('#map-error').textContent=error.message;
  }finally{
   if(job)void api('/api/library/export',{job,cancel:true}).catch(()=>{});
   exporting=null;
   exportProgress.hidden=true;
   $('#map-scope').disabled=false;
   $('#map-scope').onchange();
  }
 };
}
function syncMapExpand(){
 const buttons=topicMapBranches.querySelectorAll('.map-domain-button');
 const expanded=mapZoom>=.75&&buttons.length>0&&[...buttons].every(button=>button.getAttribute('aria-expanded')==='true');
 mapExpand.setAttribute('aria-pressed',String(expanded));
}

function drawDomains(data){
 const groups=new Map();
 for(const topic of data.topics){
  const name=topic.override||topic.automatic;
  if(!groups.has(name))groups.set(name,{name,count:0,topics:[],last:'',created:''});
  const group=groups.get(name);
  group.count+=topic.count;
  group.topics.push(topic);
  if(topic.last_viewed>group.last)group.last=topic.last_viewed;
  if(topic.created>group.created)group.created=topic.created;
 }
 if(!focusedDomain&&!mapSearch.value&&!mapPeriod.value&&mapReview.getAttribute('aria-pressed')!=='true'){
  for(const name of data.domains){
   if(!data.presets.includes(name)&&!groups.has(name))groups.set(name,{name,count:0,topics:[],last:'',created:''});
  }
 }
 const ordered=[...groups.values()].sort((a,b)=>b.count-a.count);
 const fragment=document.createDocumentFragment();
 const sides=[document.createElement('div'),document.createElement('div')];
 const heights=[0,0];
 const branches=new Map();
 const split=!focusedDomain&&ordered.length>1;
 mapTree.classList.toggle('split',split);
 for(const side of sides){
  side.className='map-side';
  fragment.append(side);
 }
 for(const group of ordered){
  const row=document.createElement('section');
  row.className='map-domain';
  row.dataset.domain=group.name;
  row.style.setProperty('--branch','hsl('+((data.domains.indexOf(group.name)*137+160)%360)+' 50% 45%)');
  const toggle=document.createElement('button');
  toggle.className='map-domain-button';
  toggle.textContent=domainLabel(group.name);
  dropDomain(toggle,group.name);
  const stats=document.createElement('small');
  stats.textContent=StellarI18n.count(group.count,'份资料','item','items');
  toggle.append(stats);
  const last=new Date(group.last||group.created);
  const idle=Math.floor((Date.now()-last.getTime())/86400000);
  if(!mapPeriod.value&&Number.isFinite(idle)){
   let review=group.last?t('最近查看')+' · '+last.toLocaleDateString(StellarI18n.locale):t('尚未查看');
   if(idle>=90&&Date.parse(group.created)<Date.now()-90*86400000){
    stats.classList.add('map-overdue');
    stats.textContent+=' · '+t('90 天未回顾');
    review=t('90 天未回顾')+' · '+review;
   }
   toggle.title=review;
   toggle.setAttribute('aria-description',review);
  }
  const samples=document.createElement('div');
  samples.className='map-samples';
  for(const topic of group.topics.slice(0,3)){
   const sample=document.createElement('button');
   sample.textContent=displayCategory(topic.category);
   sample.title=sample.textContent;
   draggableTopic(sample,topic);
   sample.onclick=()=>{
    setMapZoom(1);
    expandedTopics.add(topic.category);
    toggle.click();
    const target=[...children.children].find(node=>node.dataset.category===topic.category);
    target.open=true;
    target.querySelector('summary').focus();
    target.scrollIntoView({block:'nearest',inline:'nearest'});
   };
   samples.append(sample);
  }
  const children=document.createElement('div');
  children.className='map-children';
  function display(open){
   toggle.setAttribute('aria-expanded',String(open));
   refreshMini();
   children.hidden=!open;
   samples.hidden=open;
   if(open&&!children.childElementCount){
    for(const topic of group.topics)children.append(makeTopicBranch(topic,expandedTopics.has(topic.category),data.domains));
   }
  }
  const card=document.createElement('div');
  card.className='map-card';
  card.append(toggle);
  if(!focusedDomain){
   const focus=document.createElement('button');
   focus.className='map-focus';
   focus.textContent='◎';
   focus.title=t('聚焦领域');
   focus.setAttribute('aria-label',focus.title+' · '+domainLabel(group.name));
   focus.onclick=()=>focusDomain(group.name,mapPosition());
   card.append(focus);
   toggle.onkeydown=event=>{
    if(event.key==='Enter'&&event.shiftKey){event.preventDefault();focus.click()}
   };
  }
  toggle.onclick=event=>{if(event.detail<=1)expand(event.isTrusted)};
  function expand(scroll){
   if(mapZoom<.75){
    expandedDomains.clear();
    expandedDomains.add(group.name);
    for(const [name,show] of branches)show(name===group.name);
    setMapZoom(1);
    (children.firstElementChild||toggle).scrollIntoView({block:'nearest',inline:'nearest'});
    return;
   }
   scheduleMapSave();
   if(children.hidden)expandedDomains.add(group.name);
   else expandedDomains.delete(group.name);
   display(children.hidden);
   if(!children.hidden&&scroll)children.firstElementChild?.scrollIntoView({block:'nearest',inline:'nearest'});
   syncMapExpand();
  };
  branches.set(group.name,display);
  if(mapSearch.value.trim())expandedDomains.add(group.name);
  display(expandedDomains.has(group.name));
  row.append(card,samples,children);
  const index=split&&heights[0]>heights[1]?1:0;
  sides[index].append(row);
  heights[index]+=group.count;
 }
 topicMapBranches.replaceChildren(fragment);
 refreshMini();
 mapExpand.hidden=!ordered.length;
 syncMapExpand();
 mapExpand.onclick=()=>{
  const expand=mapExpand.getAttribute('aria-pressed')!=='true';
  setMapZoom(Math.max(1,mapZoom));
  for(const [name,show] of branches){
   if(expand)expandedDomains.add(name);
   else expandedDomains.delete(name);
   show(expand);
  }
  syncMapExpand();
 };
}

async function renderTopicMap(preferredHit){
 const revision=++topicMapRevision,status=$('#topic-map-status');
 if(!topicMapSignature)status.textContent=t('正在读取主题…');
 try{
  const search=mapSearch.value.trim();
  const data=await api('/api/library/topics?'+new URLSearchParams({days:mapPeriod.value,search}));
  if(revision!==topicMapRevision||!$('#library-dialog').open||topicMapPanel.hidden)return;
  loadMapPosition(data.storage_key);
  mapData=data;
  const allItems=data.topics.flatMap(topic=>topic.items);
  if(focusedDomain)data.topics=data.topics.filter(topic=>(topic.override||topic.automatic)===focusedDomain);
  if(search&&data.topics.length<=8)for(const topic of data.topics)expandedTopics.add(topic.category);
  if(mapReview.getAttribute('aria-pressed')==='true'){
   const recent=new Set();
   const cutoff=Date.now()-90*86400000;
   for(const topic of data.topics){
    if(Date.parse(topic.last_viewed)>=cutoff||Date.parse(topic.created)>=cutoff)recent.add(topic.override||topic.automatic);
   }
   data.topics=data.topics.filter(topic=>!recent.has(topic.override||topic.automatic));
  }
  data.total=data.topics.reduce((sum,topic)=>sum+topic.count,0);
  $('#topic-map-total').textContent=StellarI18n.count(data.total,'份资料','item','items');
  status.textContent=data.total?'':t('没有符合当前筛选条件的资料。');
  const signature=JSON.stringify([StellarI18n.language,focusedDomain,search,mapPeriod.value,data]);
  if(signature!==topicMapSignature){
   const active=document.activeElement;
   const selected=active?.closest('.topic-map-branch')?.dataset.category;
   const left=mapViewport.scrollLeft,top=mapViewport.scrollTop;
   if(search&&data.total)indexMapHits(preferredHit);
   else{
    clearMapHits();
    drawDomains(data);
   }
   topicMapSignature=signature;
   if(!left&&!top&&!focusedDomain&&!search&&mapTree.classList.contains('split')){
    const root=mapTree.querySelector('.topic-map-root');
    const delta=root.getBoundingClientRect().left-mapViewport.getBoundingClientRect().left;
    mapViewport.scrollLeft+=delta+(root.getBoundingClientRect().width-mapViewport.clientWidth)/2;
   }else if(!search)mapViewport.scrollTo(left,top);
   if(selected){
    const branch=[...topicMapBranches.querySelectorAll('details')].find(node=>node.dataset.category===selected);
    const item=active.dataset.mapItem&&branch?.querySelector('[data-map-item="'+active.dataset.mapItem+'"]');
    (item||branch?.querySelector('summary')||mapExpand).focus({preventScroll:true});
   }
  }
  if(search&&!mapHits.length&&data.total)indexMapHits();
  setMapReady(true);
  StellarLibraryPreview.sync(allItems);
  if(restorePosition){
   mapViewport.scrollTo(restorePosition.left,restorePosition.top);
   restorePosition=null;
  }
 }catch(error){
  if(revision===topicMapRevision){setMapReady(false);status.textContent=error.message}
 }
}
mapReview.onclick=async()=>{
 if(!await StellarDrafts.flush())return;
 setMapReady(false);
 StellarLibraryPreview.clear();
 mapReview.setAttribute('aria-pressed',String(mapReview.getAttribute('aria-pressed')!=='true'));
 mapPeriod.value='';
 mapPeriod.dataset.current='';
 mapViewport.scrollTo(0,0);
 await renderTopicMap();
};
mapPeriod.onchange=async()=>{
 if(!await StellarDrafts.flush()){
  mapPeriod.value=mapPeriod.dataset.current||'';
  return;
 }
 mapPeriod.dataset.current=mapPeriod.value;
 setMapReady(false);
 StellarLibraryPreview.clear();
 mapReview.setAttribute('aria-pressed','false');
 mapViewport.scrollTo(0,0);
 await renderTopicMap();
};

function showLibraryView(map){
 setMapReady(false);
 mapPinchStart=null;
 if(!map){saveMapPosition();expandMapWindow(false)}
 $('#library-dialog').dataset.view=map?'map':'list';
 $('#library-view-list').setAttribute('aria-pressed',String(!map));
 $('#library-view-map').setAttribute('aria-pressed',String(map));
 topicMapPanel.hidden=!map;
 $('#library-list-scroll').hidden=map;
 ++topicMapRevision;
}

function setLibraryTag(tag){
 libraryTagFilter.replaceChildren(new Option(t('全部标签'),''));
 if(tag)libraryTagFilter.add(new Option(tag,tag,true,true));
 libraryTagFilter.hidden=!tag;
}

async function browseLibraryTopic(category,tag=''){
 if(!await StellarDrafts.flush())return;
 clearTimeout(searchTimer);
 $('#search').value=mapSearch.value.trim();
 for(const select of Object.values(libraryFacets))select.value='';
 const categories=$('#category-filter');
 if(![...categories.options].some(option=>option.value===category))categories.add(new Option(displayCategory(category),category));
 categories.value=category;
 setLibraryTag(tag);
 $('#date-filter').value=mapPeriod.value;
 $('#sort-filter').value='updated';
 showLibraryView(false);
 await renderLibrary();
 $('#result-count').focus();
}

function makeTopicBranch(topic,open,domains){
 const branch=document.createElement('details');
 branch.className='topic-map-branch';
 branch.dataset.category=topic.category;
 branch.open=open;
 branch.ontoggle=()=>{
  if(!branch.isConnected)return;
  if(branch.open)expandedTopics.add(topic.category);
  else expandedTopics.delete(topic.category);
  scheduleMapSave();
 };
 const summary=document.createElement('summary');
 const name=document.createElement('strong');
 name.textContent=displayCategory(topic.category);
 const count=document.createElement('span');
 count.textContent=StellarI18n.count(topic.count,'份资料','item','items');
 summary.addEventListener('click',event=>{
  if(mapZoom>=.95)return;
  if(branch.open)event.preventDefault();
  setMapZoom(1);
  requestAnimationFrame(()=>summary.scrollIntoView({block:'nearest',inline:'nearest'}));
 });
 summary.append(name,count);
 draggableTopic(summary,topic);
 branch.append(summary);
 const content=document.createElement('div');
 content.className='topic-map-content';
 function button(label,action,style='secondary'){
  const control=document.createElement('button');
  control.type='button';
  control.className=style;
  control.textContent=label;
  control.onclick=()=>action().catch(error=>toast(error.message));
  return control;
 }
 if(topic.tags.length){
  const tags=document.createElement('div');
  tags.className='topic-map-tags';
  tags.setAttribute('aria-label',t('资料标签'));
  for(const tag of topic.tags){
   const control=button(tag.name,()=>browseLibraryTopic(topic.category,tag.name));
   control.title=StellarI18n.count(tag.count,'份资料','item','items');
   tags.append(control);
  }
  content.append(tags);
 }
 const heading=document.createElement('h3');
 heading.textContent=mapSearch.value.trim()?t('匹配资料'):t('最近更新');
 content.append(heading);
 for(const item of topic.items){
  const control=button(item.title,()=>StellarLibraryPreview.select(item.id),'topic-map-item');
  control.dataset.mapItem=item.id;
  const selected=StellarLibraryPreview.selected()===item.id;
  control.classList.toggle('selected',selected);
  control.setAttribute('aria-pressed',String(selected));
  content.append(control);
 }
 content.append(button(t('查看主题全部资料'),()=>browseLibraryTopic(topic.category)));
 const move=document.createElement('select');
 move.setAttribute('aria-label',t('调整所属领域'));
 move.add(new Option(t('自动归类')+' · '+domainLabel(topic.automatic),''));
 for(const domain of domains)move.add(new Option(domainLabel(domain),domain));
 move.value=topic.override;
 move.onchange=async()=>{
  move.disabled=true;
  try{await moveTopic(topic,move.value)}
  finally{move.disabled=false}
 };
 content.append(move);
 branch.append(content);
 return branch;
}

for(const [id,map] of [['library-view-list',false],['library-view-map',true]]){
 $(`#${id}`).onclick=async()=>{
  if(map===!topicMapPanel.hidden||!await StellarDrafts.flush())return;
  clearTimeout(searchTimer);
  resetMeaning();
  showLibraryView(map);
  await renderLibrary().catch(error=>toast(error.message));
 };
}
let librarySearchComposing=false;
const librarySearchHistory=$('#library-search-history')?.replaceChildren?bindLibrarySearchHistory():null;
function bindLibrarySearchHistory(){
 const input=$('#search'),field=$('#library-search-field'),menu=$('#library-search-history'),
       options=$('#library-search-options'),toggle=$('#library-search-toggle'),storage='stellar.library-search-history';
 const normalize=value=>value.trim().replace(/\s+/g,' ').toLowerCase();
 let recent=[],active=-1,draft=false,submit=false,lastResult='',showingAll=false,editing=false;
 let resultTitles=[];
 const sidebar=$('#sidebar-searches'),sideTerms=$('#sidebar-frequent'),more=$('#sidebar-search-more');
 const allDialog=$('#frequent-dialog'),allTerms=$('#frequent-all');
 const strip=$('#library-frequent'),usageKey=storage+'-usage',windowMs=30*86400000;
 // The original list has no timestamps. Keep it readable by older clients.
 function readUsage(){
  const usage=new Map(),now=Date.now();
  try{
   const saved=JSON.parse(localStorage.getItem(usageKey)||'[]');
   if(Array.isArray(saved))for(const row of saved){
    if(typeof row?.value!=='string'||!row.value.trim()||row.value.length>300||!Array.isArray(row.times))continue;
    const times=row.times.filter(time=>Number.isFinite(time)&&time>now-windowMs&&time<=now);
    if(times.length||row.pinned===true)usage.set(normalize(row.value),{value:row.value,times,position:row.position,pinned:row.pinned===true});
   }
  }catch{}
  return usage;
 }
 // The array order is the shared order for the next opening. Each open
 // window keeps its own order while counts, additions and removals sync.
 let visibleOrder=[];
 function saveUsage(rows){
  try{
   if(rows.length)localStorage.setItem(usageKey,JSON.stringify(rows.map((row,position)=>({...row,position}))));
   else localStorage.removeItem(usageKey);
  }catch{}
 }
 function openTerms(){
  const usage=readUsage(),rows=[...usage.values()];
  // Older versions stored insertion order but displayed frequency and recency.
  const migrate=rows.length>0&&rows[0].position===undefined;
  if(migrate)rows.sort((a,b)=>b.times.length-a.times.length||(b.times.at(-1)||0)-(a.times.at(-1)||0));
  rows.sort((a,b)=>Number(b.pinned)-Number(a.pinned));
  let moved=false;
  for(let i=1;i<rows.length;i++){
   const row=rows[i];
   let j=i;
   while(j>0&&!rows[j-1].pinned&&row.times.length>=rows[j-1].times.length+3){
    rows[j]=rows[j-1];
    moved=true;
    j--;
   }
   rows[j]=row;
  }
  if(migrate||moved)saveUsage(rows);
  visibleOrder=rows.map(row=>normalize(row.value));
  renderTerms(usage);
 }
 function fitTerms(){
  if(!strip.clientWidth)return;
  const top=strip.firstElementChild?.offsetTop;
  for(const chip of strip.children)chip.inert=chip.offsetTop!==top;
 }
 new ResizeObserver(fitTerms).observe(strip);
 function highlight(){
  const query=normalize(input.value);
  for(const button of strip.querySelectorAll('[aria-pressed]'))
   button.setAttribute('aria-pressed',String(normalize(button.textContent)===query));
 }
 function fitSidebar(){
  if(!sidebar.clientWidth)return;
  const viewport=sideTerms.parentElement;
  const label=sidebar.querySelector('.sidebar-label').offsetHeight;
  const gap=parseFloat(getComputedStyle(sideTerms).rowGap);
  const step=(sideTerms.firstElementChild?.offsetHeight||0)+gap;
  const reserved=Number(getComputedStyle(viewport).getPropertyValue('--reserved-rows'));
  if(!step||!sideTerms.children.length)return;
  sidebar.style.setProperty('--search-basis',label+Math.min(sideTerms.offsetHeight,reserved*step-gap)+'px');
  const rows=Math.floor((sidebar.clientHeight-label+gap)/step);
  viewport.style.setProperty('--available-height',Math.max(0,rows*step-gap)+'px');
  more.hidden=viewport.scrollHeight<=viewport.clientHeight&&currentTerms.length<=sideTerms.childElementCount;
 }
 const sideObserver=new ResizeObserver(fitSidebar);
 sideObserver.observe(sideTerms);
 sideObserver.observe(sidebar);
 sideObserver.observe(sidebar.parentElement);
 sideObserver.observe(sidebar.querySelector('.sidebar-label'));
 let currentTerms=[];
 function renderAll(){allTerms.replaceChildren(...currentTerms.map(row=>chipFor(row,false)))}
 more.onclick=()=>{renderAll();allDialog.showModal()};
 allDialog.addEventListener('close',()=>allTerms.replaceChildren());

 function togglePin(value){
  const usage=readUsage(),row=usage.get(normalize(value));
  if(!row)return;
  row.pinned=!row.pinned;
  if(!row.pinned&&!row.times.length)usage.delete(normalize(value));
  saveUsage([...usage.values()]);
  renderTerms(usage);
 }
 function chipFor({value,times,pinned},inLibrary){
  const chip=document.createElement('span'),button=document.createElement('button');
  const pin=document.createElement('button'),del=document.createElement('button');
  chip.className='frequent-term';
  button.type=pin.type=del.type='button';
  button.textContent=value;
  button.dir='auto';
  if(inLibrary)button.setAttribute('aria-pressed','false');
  button.title=value+'\n'+t('近30天搜索次数')+' · '+times.length;
  if(times.length)button.title+='\n'+t('上次搜索')+' · '+new Date(times.at(-1)).toLocaleString(document.documentElement.lang);
  button.onclick=()=>{
   if(inLibrary){choose(normalize(input.value)===normalize(value)?'':value);return}
   if(allDialog.open)allDialog.close();
   openLibrary(value).catch(e=>toast(e.message));
  };
  pin.className='term-pin';
  pin.classList.toggle('pinned',Boolean(pinned));
  pin.title=t(pinned?'取消置顶':'置顶')+' · '+value;
  pin.setAttribute('aria-label',pin.title);
  pin.innerHTML='<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="M15 3l6 6-2 1-4 4v4l-9-9h4l4-4zM10.5 13.5L4 20"/></svg>';
  pin.onclick=()=>togglePin(value);
  del.textContent='×';
  del.title=t('删除搜索记录')+' · '+value;
  del.setAttribute('aria-label',del.title);
  del.onclick=()=>remove(value,false);
  chip.append(button,pin,del);
  return chip;
 }
 let expiryTimer;
 function renderTerms(usage){
  clearTimeout(expiryTimer);
  let next=Infinity;
  for(const {times} of usage.values())if(times.length)next=Math.min(next,times[0]+windowMs);
  if(Number.isFinite(next))expiryTimer=setTimeout(()=>renderTerms(readUsage()),Math.min(2147483647,Math.max(1,next-Date.now()+1)));
  const order=new Set(visibleOrder.filter(key=>usage.has(key)));
  for(const key of usage.keys())order.add(key);
  visibleOrder=[...order];
  const rows=visibleOrder.map(key=>usage.get(key)).sort((a,b)=>Number(b.pinned)-Number(a.pinned));
  sidebar.hidden=strip.hidden=!rows.length;
  if(!rows.length&&allDialog.open)allDialog.close();
  strip.replaceChildren(...rows.slice(0,50).map(row=>chipFor(row,true)));
  sideTerms.replaceChildren(...rows.slice(0,50).map(row=>chipFor(row,false)));
  currentTerms=rows;
  if(allDialog.open)renderAll();
  highlight();
  fitTerms();
  fitSidebar();
 }
 // Keep the current target stable while the search box loses focus.
 strip.addEventListener('pointerdown',event=>event.preventDefault());
 function readRecent(){
  try{
   const saved=JSON.parse(localStorage.getItem(storage)||'[]');
   return Array.isArray(saved)?saved.filter(value=>typeof value==='string'&&value.trim()&&value.length<=300).slice(0,20):[];
  }catch{return recent}
 }
 recent=readRecent();
 function persist(usage){
  saveUsage([...usage.values()]);
  try{localStorage.setItem(storage,JSON.stringify(recent))}catch{}
  toggle.hidden=!recent.length;
  renderTerms(usage);
 }
 function remember(value){
  draft=submit=false;
  if(!value||value.length>300)return;
  recent=[value,...readRecent().filter(entry=>normalize(entry)!==normalize(value))].slice(0,20);
  const usage=readUsage(),key=normalize(value);
  const times=usage.get(key)?.times||[];
  times.push(Date.now());
  usage.set(key,{value,times,pinned:usage.get(key)?.pinned===true});
  persist(usage);
 }
 function commit(){if(draft&&input.value.trim()===lastResult)remember(lastResult)}
 function expanded(value){
  menu.hidden=!value;
  for(const node of [input,toggle])node.setAttribute('aria-expanded',String(value));
  active=-1;
  input.removeAttribute('aria-activedescendant');
 }
 function searchNow(){
  clearTimeout(searchTimer);
  void renderLibrary().catch(error=>toast(error.message));
 }
 function dismiss(){editing=false;expanded(false)}
 function choose(value){
  resetMeaning();
  input.focus();
  input.value=value;
  dismiss();
  draft=submit=Boolean(value);
  highlight();
  searchNow();
 }
 function selectOption(index){
  active=index;
  for(const [i,option] of [...options.children].entries())option.setAttribute('aria-selected',String(i===active));
  const selected=options.children[active];
  input.setAttribute('aria-activedescendant',selected.id);
  selected.scrollIntoView({block:'nearest'});
 }
 function remove(value,inMenu=true){
  const key=normalize(value),previous=active;
  recent=readRecent().filter(entry=>normalize(entry)!==key);
  if(normalize(input.value)===key)draft=submit=false;
  const usage=readUsage();
  usage.delete(key);
  // Keep the clear action reachable even after removing the last recent entry.
  if(!recent.length&&usage.size)recent=[...usage.values()].sort((a,b)=>(b.times.at(-1)||0)-(a.times.at(-1)||0)).slice(0,20).map(row=>row.value);
  persist(usage);
  if(!inMenu){dismiss();return}
  show(showingAll);
  if(previous>=0&&options.children.length)selectOption(Math.min(previous,options.children.length-1));
 }
 function show(all=false){
  if(librarySearchComposing)return;
  showingAll=all;
  const query=normalize(input.value);
  const words=query.split(' ').filter(Boolean);
  const score=value=>{
   const term=normalize(value);
   if(term===query)return 4;
   if(term.startsWith(query))return 3;
   if(term.includes(query)||words.every(word=>term.includes(word)))return 2;
   return words.length>1&&words.some(word=>term.includes(word))?1:0;
  };
  // Stable scoring keeps recent searches first among equally relevant suggestions.
  const candidates=new Map();
  function add(value,fromHistory){
   const key=normalize(value),rank=all||!query?1:score(value);
   if(rank&&!candidates.has(key))candidates.set(key,{value,rank,fromHistory});
  }
  for(const value of recent)add(value,true);
  if(!all&&query&&query===normalize(lastResult)){
   for(const title of resultTitles)add(title,false);
  }
  const matches=[...candidates.values()].sort((a,b)=>b.rank-a.rank).slice(0,5);
  const heading=t(matches.some(match=>!match.fromHistory)?'搜索建议':'近期搜索');
  menu.querySelector('.search-history-heading span').textContent=heading;
  options.setAttribute('aria-label',heading);
  $('#library-search-clear').hidden=!matches.some(match=>match.fromHistory);
  options.replaceChildren();
  for(const [index,{value,fromHistory}] of matches.entries()){
   const option=document.createElement('div');
   option.id='library-search-option-'+index;
   option.setAttribute('role','option');
   option.setAttribute('aria-selected','false');
   option.dataset.value=value;
   const label=document.createElement('span'),removeButton=document.createElement('button');
   label.className='search-history-label';
   label.textContent=value;
   removeButton.className='search-history-remove';
   removeButton.type='button';
   removeButton.tabIndex=-1;
   removeButton.setAttribute('aria-hidden','true');
   removeButton.title=t('删除此条搜索记录（Shift + Delete）');
   removeButton.textContent='×';
   removeButton.onclick=event=>{event.stopPropagation();remove(value)};
   option.title=value;
   option.addEventListener('pointerdown',event=>event.preventDefault());
   option.onclick=()=>choose(value);
   option.append(label);
   if(fromHistory)option.append(removeButton);
   options.append(option);
  }
  expanded(matches.length>0);
 }
 window.addEventListener('storage',event=>{
  if(event.storageArea!==localStorage||(event.key!==storage&&event.key!==usageKey&&event.key!==null))return;
  const selected=options.children[active]?.dataset.value,query=normalize(input.value);
  const latest=readRecent();
  if(recent.some(value=>normalize(value)===query)&&!latest.some(value=>normalize(value)===query))draft=submit=false;
  recent=latest;toggle.hidden=!recent.length;
  renderTerms(readUsage());
  if(menu.hidden)return;
  show(showingAll);
  const index=[...options.children].findIndex(option=>option.dataset.value===selected);
  if(index>=0)selectOption(index);
 });
 toggle.hidden=recent.length===0;
 toggle.onclick=()=>{if(!menu.hidden){dismiss();return}input.focus();editing=false;show(true)};
 $('#library-search-clear').onclick=()=>{
  recent=[];draft=submit=false;persist(new Map());input.focus();dismiss();
 };
 input.addEventListener('click',()=>{if(menu.hidden){editing=true;show()}});
 input.addEventListener('dblclick',()=>{if(!librarySearchComposing){input.select();dismiss()}});
 function changed(){
  draft=true;submit=false;editing=true;highlight();show();
 }
 input.addEventListener('input',event=>{if(!librarySearchComposing&&!event.isComposing)changed()});
 input.addEventListener('compositionstart',()=>{librarySearchComposing=true;clearTimeout(searchTimer);dismiss()});
 input.addEventListener('compositionend',()=>{librarySearchComposing=false;changed()});
 input.addEventListener('blur',commit);
 field.addEventListener('keydown',event=>{
  if(event.target===input||event.key!=='Escape'||menu.hidden)return;
  event.preventDefault();event.stopPropagation();input.focus();dismiss();
 });
 field.addEventListener('focusout',event=>{if(!field.contains(event.relatedTarget))dismiss()});
 $('#library-dialog').addEventListener('close',()=>{librarySearchComposing=false;commit();dismiss()});
 input.addEventListener('keydown',event=>{
  if(librarySearchComposing||event.isComposing||event.keyCode===229){event.stopPropagation();return}
  if(event.metaKey||event.ctrlKey||event.altKey)return;
  if(event.shiftKey&&['Delete','Backspace'].includes(event.key)&&active>=0&&!menu.hidden){
   const option=options.children[active];
   if(option.querySelector('.search-history-remove'))remove(option.dataset.value);
  }
  else if(event.key==='Enter'&&active>=0&&!menu.hidden)choose(options.children[active].dataset.value);
  else if(event.key==='Enter'){
   dismiss();
   if(!draft)return;
   if(input.value.trim()===lastResult)commit();
   else {submit=true;searchNow()}
  }else if(event.key==='Escape'&&(!menu.hidden||editing&&input.value.trim()!==lastResult))dismiss();
  else if((event.key==='ArrowDown'||event.key==='ArrowUp')&&!menu.hidden){
   const size=options.children.length,step=event.key==='ArrowDown'?1:-1;
   selectOption(active<0?(step>0?0:size-1):(active+step+size)%size);
  }else return;
  event.preventDefault();event.stopPropagation();
 });
 openTerms();
 return {openTerms,refresh:()=>renderTerms(readUsage()),choose,invalidateTitles(query){
  if(!resultTitles.length)return;
  resultTitles=[];
  if(editing&&!menu.hidden&&query===lastResult)show();
 },accept(query,items){
  const titles=items.map(item=>item.title).filter(Boolean);
  const changed=query!==lastResult||titles.length!==resultTitles.length||titles.some((value,index)=>value!==resultTitles[index]);
  lastResult=query;resultTitles=titles;
  highlight();
  if(changed&&editing&&active<0&&document.activeElement===input&&input.value.trim()===query)show();
  if(submit||document.activeElement!==input)commit();
 }};
}
let meaningRevision=0,meaningSnapshot=null;
function resetMeaning(){
 ++meaningRevision;meaningSnapshot=null;
 $('#library-meaning').hidden=true;
 $('#library-meaning-search').disabled=false;
 $('#library-meaning-settings').hidden=true;
 $('#library-meaning-status').textContent='';
 $('#library-meaning-hits').replaceChildren();
}
function meaningIsCurrent(snapshot,data){
 return snapshot.generation===data.meaning_generation&&snapshot.items.every(item=>data.meaning_revisions?.[item.id]===item.revision);
}
$('#library-meaning-settings').onclick=()=>{
 $('#settings-open').click();
 $('#semantic-enabled').focus();
};
$('#library-meaning-search').onclick=async()=>{
 const filters=JSON.parse(libraryQueryKey),revision=++meaningRevision,button=$('#library-meaning-search');
 if(filters.q!==$('#search').value.trim()||!filters.q)return;
 const hits=$('#library-meaning-hits'),status=$('#library-meaning-status');
 meaningSnapshot=null;button.disabled=true;hits.replaceChildren();$('#library-meaning-settings').hidden=true;
 status.textContent=t('正在按意思查找…');
 try{
  const data=await api('/api/library/meaning?'+new URLSearchParams(filters));
  if(revision!==meaningRevision)return;
  const items=data.items.filter(item=>!globalThis.StellarArchiveActions?.isDeleted(item.id));
  meaningSnapshot={generation:data.meaning_generation,items:items.map(({id,revision})=>({id,revision}))};
  if(items.length){
   const params=new URLSearchParams({...filters,limit:1});
   for(const item of items)params.append('meaning_id',item.id);
   const current=await api('/api/library?'+params);
   if(revision!==meaningRevision)return;
   if(current.total>5||!meaningIsCurrent(meaningSnapshot,current)){
    resetMeaning();$('#library-meaning').hidden=current.total>5;return;
   }
  }
  status.textContent=[items.length?t('语义相关资料'):data.notice?'':t('未找到达到相似度阈值的资料。'),data.notice?StellarI18n.message(data.notice):''].filter(Boolean).join(' · ');
  $('#library-meaning-settings').hidden=!data.notice;
  for(const item of items){
   const article=document.createElement('article');article.className='library-result';
   const open=document.createElement('button');open.type='button';open.className='secondary';open.textContent=item.title;
   open.onclick=()=>detail(item.id,true).catch(error=>toast(error.message));
   const evidence=document.createElement('p');evidence.textContent=t(item.source==='summary'?'摘要':item.source==='title'?'标题':'索引片段')+' · '+item.text;
   article.append(open,evidence);
   if(item.origin.page){
    const page=document.createElement('button');page.type='button';page.className='secondary';
    page.dataset.originItem=item.id;page.dataset.origin=JSON.stringify(item.origin);
    page.textContent=item.origin.name+' · p.'+item.origin.page;article.append(page);
   }
   hits.append(article);
  }
 }catch(error){
  if(revision===meaningRevision){status.textContent=error.message;$('#library-meaning-settings').hidden=false}
 }finally{if(revision===meaningRevision)button.disabled=false}
};
$('#library-dialog').addEventListener('close',()=>{resetMeaning();++topicMapRevision});
async function renderLibrary(){
 if(!topicMapPanel.hidden)return renderTopicMap();
 if(librarySearchComposing)return;
 const filters={q:$('#search').value.trim(),sort:$('#sort-filter').value};
 for(const [name,select] of Object.entries(libraryFacets))filters[name]=select.value;
 const key=JSON.stringify(filters);if(key!==libraryQueryKey){resetMeaning();libraryQueryKey=key;libraryOffset=0}
 if(key!==lastRenderedLibraryKey||libraryOffset!==lastRenderedLibraryOffset)librarySearchHistory?.invalidateTitles(filters.q);
 const revision=++libraryRequestRevision,offset=libraryOffset,snapshot=meaningSnapshot;
 const params=new URLSearchParams({...filters,offset,limit:100});
 for(const item of snapshot?.items||[])params.append('meaning_id',item.id);
 const data=await api('/api/library?'+params);
 if(!topicMapPanel.hidden||librarySearchComposing||filters.q!==$('#search').value.trim()||revision!==libraryRequestRevision||key!==libraryQueryKey||offset!==libraryOffset)return;
 if(data.total&&offset>=data.total){libraryOffset=Math.floor((data.total-1)/100)*100;return renderLibrary()}
 const items=data.items.filter(item=>!globalThis.StellarArchiveActions?.isDeleted(item.id));libraryResults=items;
 if(snapshot&&snapshot===meaningSnapshot&&!meaningIsCurrent(snapshot,data))resetMeaning();
 if(filters.q&&data.total<=5)$('#library-meaning').hidden=false;
 else if(!$('#library-meaning').hidden)resetMeaning();
 librarySearchHistory?.accept(filters.q,items);
 const cats=[...new Set([...libraryCategories,...(filters.category?[filters.category]:[])])];$('#category-filter').innerHTML=t('<option value="">全部主题</option>')+cats.map(category=>`<option value="${esc(category)}" ${category===filters.category?'selected':''}>${esc(displayCategory(category))}</option>`).join('');
 $('#result-count').textContent=StellarI18n.count(data.total,'份资料','item','items');$('#empty').hidden=items.length>0;
 const activeFacets=Object.entries(libraryFacets).filter(([name])=>Boolean(filters[name]));
 const resultFilters=$('#library-result-filters');
 resultFilters.hidden=!items.length||!activeFacets.length;
 if(!resultFilters.hidden)$('#library-filter-count').textContent=StellarI18n.count(activeFacets.length,'项筛选','active filter','active filters');
 if(!items.length){
  const terms=[...new Set(filters.q.split(/\s+/).filter(Boolean))];
  const suggestions=$('#library-single-terms');
  suggestions.replaceChildren();
  if(terms.length>1){
   suggestions.append(t('试试单个关键词'));
   for(const term of terms){
    const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent=term;
    button.onclick=()=>{const input=$('#search');input.value=term;input.focus();input.dispatchEvent(new Event('input',{bubbles:true}))};
    suggestions.append(' ',button);
   }
  }
  $('#library-empty-default').hidden=activeFacets.length>0;
  $('#library-empty-filters').hidden=activeFacets.length===0;
  $('#library-active-filters').textContent=activeFacets.map(([name,select])=>
   name==='category'?displayCategory(filters.category):select.selectedOptions[0].textContent
  ).join(' · ');
 }
 $('#library-pager').hidden=data.total<=100;$('#library-prev').disabled=offset===0;$('#library-next').disabled=offset+items.length>=data.total;$('#library-page').textContent=(Math.floor(offset/100)+1)+' / '+Math.max(1,Math.ceil(data.total/100));
 const listScroll=$('#library-list-scroll'),scroll=key===lastRenderedLibraryKey&&offset===lastRenderedLibraryOffset?listScroll.scrollTop:0,focused=document.activeElement?.closest?.('#items .library-row')?.dataset.id;
 const expanded=new Set([...$('#items').querySelectorAll('details[open]')].map(node=>node.closest('[data-result-id]').dataset.resultId));
 const markup=items.map(libraryRow).join('');if(markup!==lastLibraryMarkup){lastLibraryMarkup=markup;$('#items').innerHTML=markup;bindDetails($('#items'),items);for(const node of $('#items').querySelectorAll('[data-result-id]'))if(expanded.has(node.dataset.resultId))node.querySelector('details')?.setAttribute('open','')}listScroll.scrollTop=scroll;lastRenderedLibraryKey=key;lastRenderedLibraryOffset=offset;globalThis.StellarLibraryPreview?.sync(items);if(focused)$('#items').querySelector('[data-id="'+focused+'"]')?.focus({preventScroll:true});updateSummaryProgress();
}
$('#library-prev').onclick=()=>{libraryOffset=Math.max(0,libraryOffset-100);void renderLibrary().catch(error=>toast(error.message))};
$('#library-next').onclick=()=>{libraryOffset+=100;void renderLibrary().catch(error=>toast(error.message))};
for(const select of [...Object.values(libraryFacets),$('#sort-filter')])select.onchange=()=>{
 if(!libraryTagFilter.value)setLibraryTag('');
 return renderLibrary().catch(error=>toast(error.message));
};
$('#library-clear-filters').onclick=$('#library-clear-result-filters').onclick=()=>{
 clearTimeout(searchTimer);
 for(const select of Object.values(libraryFacets))select.value='';
 setLibraryTag('');
 $('#result-count').focus({preventScroll:true});
 void renderLibrary().catch(error=>toast(error.message));
};
async function openLibrary(term){
 document.body.classList.remove('mobile-sidebar');
 showLibraryView(false);
 $('#library-dialog').showModal();
 librarySearchHistory?.openTerms();
 if(typeof term==='string'){
  for(const select of Object.values(libraryFacets))select.value='';
  setLibraryTag('');
  libraryOffset=0;
  librarySearchHistory.choose(term);
  return;
 }
 await renderLibrary();
 $('#search').focus();
}
async function toggleLibrary(){
 const dialog=$('#library-dialog');
 if(dialog.open){
  // A child modal owns the keyboard until it is dismissed.
  const active=document.activeElement?.closest('dialog[open]');if(active&&active!==dialog)return;
  dialog.querySelector('.dialog-head button[aria-label]').click();
 }else await openLibrary();
}
$('#library-open').onclick=$('#library-shortcut').onclick=()=>openLibrary().catch(e=>toast(e.message));
function queueLibrarySearch(event){
 resetMeaning();
 if(librarySearchComposing||event.isComposing)return;
 clearTimeout(searchTimer);searchTimer=setTimeout(()=>renderLibrary().catch(e=>toast(e.message)),180);
}
$('#search').oninput=$('#search').oncompositionend=queueLibrarySearch;
$('#new-chat').onclick=newChat;
$('#sidebar-toggle').onclick=()=>{if(window.innerWidth<=700)document.body.classList.toggle('mobile-sidebar');else{document.body.classList.toggle('sidebar-hidden');$('#workspace').classList.toggle('sidebar-hidden')}};
$('#chat-scroll').onclick=()=>document.body.classList.remove('mobile-sidebar');
// Save title drafts on a blank-area click; form buttons retain their explicit actions.
document.addEventListener('compositionstart',event=>{if(event.target.matches('#rename-title,#preview-title-input'))event.target.dataset.composing='true'});
document.addEventListener('compositionend',event=>{if(event.target.matches('#rename-title,#preview-title-input'))delete event.target.dataset.composing});
document.addEventListener('pointerdown',event=>{
 if(event.button!==0||event.target.closest('#link-dialog,button,a,input,textarea,select,summary,label,[contenteditable]'))return;
 for(const selector of ['#title-editor','#preview-title-editor']){
  const form=$(selector),input=form?.querySelector('input');
  if(form&&!form.hidden&&form.closest('dialog')?.open&&!form.contains(event.target)&&input&&!input.disabled&&!input.dataset.composing)form.requestSubmit();
 }
},true);
// The backdrop targets the dialog itself; its padding and scrollbar do too.
function bindBackdropDismiss(dialog,{checkCancel=false}={}){
 let startedOutside=false;
 const outside=event=>{const rect=dialog.getBoundingClientRect();return event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom};
 dialog.addEventListener('pointerdown',event=>{startedOutside=event.button===0&&event.target===dialog&&outside(event)});
 dialog.addEventListener('pointercancel',()=>{startedOutside=false});
 dialog.addEventListener('click',event=>{
  const dismiss=startedOutside&&event.target===dialog&&outside(event);
  startedOutside=false;
  if(dismiss&&(!checkCancel||dialog.dispatchEvent(new Event('cancel',{cancelable:true}))))dialog.close();
 });
 dialog.addEventListener('close',()=>{startedOutside=false});
}
document.querySelectorAll('dialog').forEach(dialog=>bindBackdropDismiss(dialog,{checkCancel:dialog.id==='link-dialog'}));
document.addEventListener('keydown',e=>{if((e.metaKey||e.ctrlKey)&&!e.altKey&&['k','j'].includes(e.key.toLowerCase())){e.preventDefault();if(e.repeat||$('#link-dialog').open)return;e.key.toLowerCase()==='k'?toggleLibrary().catch(e=>toast(e.message)):newChat()}});
function resizeInput(){const input=$('#message-input');input.style.height='auto';input.style.height=Math.min(input.scrollHeight,220)+'px';updateSend()}
function updateSend(){$('#send-button').disabled=sending||(!$('#message-input').value.trim()&&!attachedFiles.length)}
$('#message-input').oninput=resizeInput;
$('#message-input').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();if(!$('#send-button').disabled)$('#composer-form').requestSubmit()}};
const attachmentPreviews=new WeakMap();
const isImageFile=file=>(file.type||'').startsWith('image/')||/\.(png|jpe?g|gif|webp|heic|heif|hif)$/i.test(file.name);
function releaseAttachment(file){const url=attachmentPreviews.get(file);if(url){URL.revokeObjectURL(url);attachmentPreviews.delete(file)}}
function renderAttachments(){
 $('#attachments').innerHTML=attachedFiles.map((file,index)=>{
  let image='';if(isImageFile(file)){try{let url=attachmentPreviews.get(file);if(!url){url=URL.createObjectURL(file);attachmentPreviews.set(file,url)}image='<button type="button" class="image-open" data-image-view aria-label="'+esc(t('查看图片：')+file.name)+'"><img src="'+url+'" alt="'+esc(file.name)+'"></button>'}catch{}}
  return ui`<div class="attachment">${image}<span title="${esc(file.name)}">▧ ${esc(file.name)}</span><button type="button" data-remove="${index}" aria-label="移除 ${esc(file.name)}">×</button></div>`;
 }).join('')+(attachedFiles.length?t('<p class="bundle-composer-hint">同次文字、图片和附件将归档在一起。启用 AI 摘要或提问时，文字和支持的图片会发送给所选模型。</p>'):'');
 $('#attachments').querySelectorAll('[data-remove]').forEach(button=>button.onclick=()=>{const [removed]=attachedFiles.splice(Number(button.dataset.remove),1);releaseAttachment(removed);renderAttachments()});updateSend();
}
function attach(files){for(const file of files){
 if(file.size>1024**3){toast(file.name+t(' 超过 1 GB'));continue}
 if(attachedFiles.length>=20||attachedFiles.reduce((sum,item)=>sum+item.size,0)+file.size>2*1024**3){toast(t('每次最多 20 个附件，单个 1 GB，总计 2 GB'));continue}
 if(isImageFile(file)&&attachedFiles.filter(isImageFile).length>=8){toast(t('每次最多 8 张图片'));continue}
 attachedFiles.push(file)
}renderAttachments();$('#message-input').focus()}
$('#attach-button').onclick=()=>$('#file-input').click();$('#file-input').onchange=e=>{attach([...e.target.files]);e.target.value=''};
$('#message-input').addEventListener('paste',event=>{const data=event.clipboardData;if(!data)return;const files=StellarUploads.fromClipboard(data);if(files.length){event.preventDefault();const text=data.getData('text/plain');if(text){const input=$('#message-input');input.setRangeText(text,input.selectionStart,input.selectionEnd,'end');resizeInput()}attach(files)}});
let dragDepth=0;
window.addEventListener('drop',()=>{dragDepth=0;$('#drag-overlay').hidden=true},true);
window.addEventListener('dragenter',e=>{if([...e.dataTransfer.types].includes('Files')){e.preventDefault();dragDepth++;$('#drag-overlay').hidden=false}});
window.addEventListener('dragover',e=>{if([...e.dataTransfer.types].includes('Files'))e.preventDefault()});
window.addEventListener('dragleave',()=>{dragDepth=Math.max(0,dragDepth-1);if(!dragDepth)$('#drag-overlay').hidden=true});
window.addEventListener('drop',e=>{if(e.dataTransfer.files.length){e.preventDefault();attach([...e.dataTransfer.files])}dragDepth=0;$('#drag-overlay').hidden=true});
document.querySelectorAll('[data-suggestion]').forEach(b=>b.onclick=()=>{if(b.dataset.suggestion==='file'){$('#input-mode').value='auto';updateInputMode();$('#file-input').click()}else{$('#input-mode').value=b.dataset.suggestion==='archive'?'auto':'library';$('#archive-only').checked=false;updateInputMode();$('#message-input').value='';resizeInput();$('#message-input').focus()}});
async function readFile(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(Error(t('无法读取 ')+file.name));reader.readAsDataURL(file)})}
function canReadChatGPT(url){try{const u=new URL(url);return u.protocol==='https:'&&['chatgpt.com','chat.openai.com'].includes(u.hostname)&&/^\/(c|share)\/[a-zA-Z0-9_-]+\/?$/.test(u.pathname)}catch{return false}}
function canReadWebPage(url){try{const u=new URL(url);return ['http:','https:'].includes(u.protocol)&&!u.username&&!u.password&&!/\.(pdf|zip|rar|7z|dmg|exe|docx?|xlsx?|pptx?|png|jpe?g|gif|mp[34])$/i.test(u.pathname)}catch{return false}}
function itemState(item){
 const progress=item.summary_progress;
 if(progress?.active && progress.operation==='summary'){
  return progress.stage==='queued'?t('排队中'):states.processing;
 }
 if(item.state==='needs_content'&&item.addition_count)return t('有追加资料');return item.state==='waiting_login'&&!canReadChatGPT(item.url)?t('等待页面确认'):states[item.state]}
function isReading(item){return ['queued_capture','opening_browser','waiting_login','confirming_login','waiting_browser_close','reading'].includes(item.state)}
function captureErrorMessage(error){
// Older archives can contain the driver's multi-line connection trace.
 if(/Timeout \d+ms exceeded/.test(error)&&error.includes('<ws connecting>'))return t('专用 Chrome 未及时就绪。请重新读取；若仍超时，可在常用浏览器中采集。');
 if(/net::ERR_CONNECTION_(?:CLOSED|RESET) at https:\/\/(?:chatgpt\.com|chat\.openai\.com)\//.test(error))return t('加载会话时网络连接断开。请在设置中测试 ChatGPT 连接，检查采集代理后重新读取。');
 if(/net::ERR_ABORTED at https:\/\/(?:chatgpt\.com|chat\.openai\.com)\/(?:c|share)\//.test(error))return t('会话页面加载被中断。请重新读取，或在已打开该会话的常用浏览器中采集。');
 return StellarI18n.message(error);
}
function captureControls(item){
 if(!canReadChatGPT(item.url))return webCaptureControls(item);
 const action=captureActions.get(item.id);
 const hasText=item.text_length>0||item.text?.trim()||(item.text_length===undefined&&['error','ready','processing','pending'].includes(item.state));
 const summaryButton=hasText?`<button data-summarize="${item.id}" ${action?.pending||item.summary_progress?.active||item.state==='processing'?'disabled':''}>${item.state==='processing'?t('摘要生成中…'):item.summary?t('重新生成摘要'):t('重试摘要')}</button>`:'';
 const feedback=action?`<span class="capture-feedback ${action.error?'capture-error':''}" role="status">${esc(action.text)}</span>`:'';
 const pending=action?.pending||item.summary_progress?.active||action?.accepted&&item.state==='waiting_login';
 const disabled=pending||item.state==='processing'?'disabled aria-busy="true"':'';
 if(isReading(item))return ui`<div class="capture-actions">${feedback}<span>${item.state==='queued_capture'?t('读取任务已排队，可随时停止。'):item.state==='opening_browser'?t('正在启动普通 Chrome…'):item.state==='waiting_login'?t('请在普通 Chrome 中登录并打开目标会话，然后点击下方确认。'):item.state==='confirming_login'?t('已收到登录确认，正在连接原窗口读取正文…'):item.state==='waiting_browser_close'?t('请关闭本项目的专用 Chrome 窗口，程序会自动继续；你的登录资料会保留。'):esc(item.error||t('正在读取会话正文…'))}</span>${item.state==='waiting_login'&&supportsCapture?`<button class="confirm-login" data-confirm-login="${item.id}" ${disabled}>${pending?t('确认中…'):t('我已登录，开始读取')}</button>`:''}<button data-cancel-capture="${item.id}" ${action?.pending?'disabled':''}>停止读取</button></div>`;
 return ui`<div class="capture-actions">${feedback}${item.error&&!item.error.startsWith('会话链接已收藏')?`<span class="capture-error">${esc(captureErrorMessage(item.error).slice(0,450))}</span>`:''}${summaryButton}<button data-capture="${item.id}" ${disabled}>${!supportsCapture?t('后台需要重启'):item.state==='needs_content'&&(!item.error||item.error.startsWith('会话链接已收藏'))?t('打开普通浏览器登录'):t('重新读取网页')}</button><button data-extension-help>使用常用浏览器采集</button></div>`;
}
function webCaptureControls(item){
 if(!canReadWebPage(item.url))return '';
 const action=captureActions.get(item.id),disabled=action?.pending||item.summary_progress?.active||item.state==='processing'?'disabled':'';
 const summaryButton=item.company_data&&(item.text_length>0||item.text?.trim())?`<button data-summarize="${item.id}" ${disabled}>${t('生成摘要')}</button>`:'';
 const feedback=action?`<span class="capture-feedback" role="status">${esc(action.text)}</span>`:'';
 if(isReading(item))return ui`<div class="capture-actions">${feedback}<span>${item.state==='waiting_login'?t('请在浏览器完成登录并展开目标内容，然后确认读取；只保存已加载的内容。'):esc(StellarI18n.message(item.error||t('正在读取网页…')))}</span>${item.state==='waiting_login'?`<button data-confirm-login="${item.id}" ${disabled}>${t('页面已打开，开始读取')}</button>`:''}<button data-cancel-capture="${item.id}" ${disabled}>停止读取</button></div>`;
 return ui`<div class="capture-actions">${feedback}${item.error?`<span class="capture-error">${esc(captureErrorMessage(item.error).slice(0,450))}</span>`:''}${summaryButton}<button data-capture="${item.id}" ${disabled}>浏览器读取网页</button><button data-extension-help>使用常用浏览器采集</button></div>`;
}
function refreshCaptureUI(){renderChat(false);if($('#detail-dialog').open&&!$('#detail-edit')&&(!$('#title-editor')||$('#title-editor').hidden)&&(!$('#tag-editor')||$('#tag-editor').hidden)&&!StellarNotes.isDirty(selectedId)&&!globalThis.StellarAttachmentOrder?.isBusy(selectedId))detail(selectedId).catch(()=>{})}
async function performCaptureAction(id,action){
 if(captureActions.get(id)?.pending)return;
 captureActions.set(id,{pending:true,text:action==='confirm'?t('正在提交登录确认…'):action==='cancel'?t('正在停止读取…'):action==='summary'?t('正在提交摘要任务…'):t('正在提交读取请求…')});refreshCaptureUI();
 try{
  if(action==='summary'){try{await api('/api/items/'+id,{})}catch(e){if(!(e.originalMessage||e.message).includes('正在处理'))throw e}captureActions.set(id,{text:t('摘要任务已提交，使用已保存的正文，无需重新读取网页。')});await refresh()}
  else if(action==='confirm')await confirmLogin(id);
  else if(action==='cancel'){const result=await api('/api/items/'+id+'/cancel-capture',{});captureActions.set(id,{text:result.stopped===true?t('已停止读取，已有资料保持不变。'):t('正在停止读取…')});await refresh()}
  else{await requestCapture(id);captureActions.delete(id)}
 }catch(e){captureActions.set(id,{error:true,text:t('操作失败：')+e.message});toast(e.message)}
 finally{const state=captureActions.get(id);if(state)state.pending=false;refreshCaptureUI()}
}
// Delegate clicks once: polling may update cards without removing their handler.
document.addEventListener('click',event=>{
 const button=event.target.closest?.('[data-confirm-login],[data-capture],[data-cancel-capture],[data-summarize],[data-extension-help]');
 if(!button||button.disabled)return;
 event.preventDefault();
 if(button.hasAttribute('data-extension-help')){void StellarExtensionUI.open({api,toast});return}
 if(button.dataset.summarize)void performCaptureAction(button.dataset.summarize,'summary');
 else if(button.dataset.confirmLogin)void performCaptureAction(button.dataset.confirmLogin,'confirm');
 else if(button.dataset.cancelCapture)void performCaptureAction(button.dataset.cancelCapture,'cancel');
 else if(button.dataset.capture)void performCaptureAction(button.dataset.capture,'capture');
});

async function requestCapture(id){
 const status=await api('/api/status');token=status.token;supportsWebCapture=status.capabilities?.generic_page_capture===true;supportsCapture=status.capabilities?.conversation_capture===true&&status.capabilities?.manual_browser_login===true&&status.capabilities?.in_place_browser_read===true;
 $('#service-alert').hidden=supportsCapture;
 if(!(canReadChatGPT(allItems.find(i=>i.id===id)?.url)?supportsCapture:supportsWebCapture))throw Error(t('后台仍是旧版本，没有启动浏览器。请等待当前任务完成后重启程序，再刷新此页面。'));
 const result=await api('/api/items/'+id+'/capture',{});
 if(result.capture_started!==true)throw Error(t('后台未确认读取任务，浏览器未启动。请重启知识秘书后重试。'));
 if(['needs_content','error'].includes(result.item?.state))throw Error(result.item.error||t('浏览器启动失败，请查看资料详情。'));
 await refresh();
 const current=allItems.find(i=>i.id===id)||result.item;
 if(['needs_content','error'].includes(current?.state))throw Error(current.error||t('浏览器启动失败。'));
 if(!canReadChatGPT(current?.url)){toast(t('请在任务浏览器中登录并展开内容，然后点击「页面已打开，开始读取」。'));return}
 toast(current?.state==='waiting_login'?t('已请求 Chrome 打开会话。请登录后点击「我已登录，开始读取」。'):t('读取任务已提交，正在启动普通 Chrome…'));
}
async function confirmLogin(id){
 const result=await api('/api/items/'+id+'/confirm-login',{});
 if(result.login_confirmed!==true)throw Error(t('后台未确认登录，请重启知识秘书后重试。'));
 if(result.item){const index=allItems.findIndex(i=>i.id===id);if(index>=0)allItems[index]=result.item}
 captureActions.set(id,{accepted:true,at:Date.now(),text:t('后台已收到登录确认。正在连接同一个浏览器窗口，登录状态保持在原实例中。')});
 await refresh();
}

function archiveReply(result){const i=result.item;
 if(result.created===false&&result.updated===false)return t('这份资料已经在知识库里了，可以直接打开查看。');
 if(i.local_path_target&&!i.custom_url)return t('本地位置已保存，双击卡片可打开。');
 if(i.kind==='note'&&i.user_context?.startsWith('【日期解析】')&&!i.summary)return t('已归档：')+'\n\n'+i.user_context.split('\n').slice(2).join('\n');
 if(i.scan_summary_available&&!i.summary){
  if(i.state==='error')return t('PDF 原件已归档。')+' '+StellarI18n.message(i.error);
  if(i.state==='saved'||!$('#auto-ai').checked)return t('PDF 原件已归档。可在资料详情中点击「重新整理」，生成前几页的摘要。');
  return t('PDF 原件已归档，正在整理前几页的图像。');
 }
 if(i.state==='saved')return t('已归档并建立搜索索引，未调用 AI；需要时可在资料详情中点击「重新整理」。');
 if(i.has_group_links&&i.state==='processing'&&i.error==='正在读取本组链接…')return t('本组链接已归为一档，正在后台读取可访问的正文。');
 if(canReadChatGPT(i.url)&&i.state==='needs_content'&&!supportsCapture)return t('链接已保存，但当前后台仍是旧版本，尚未启动浏览器读取正文。请等待当前任务完成后重启程序，再刷新此页面。');
 if(!canReadChatGPT(i.url)&&isReading(i))return t('正在准备浏览器采集。请在任务网页完成登录并展开要保存的内容，再点击「页面已打开，开始读取」。仅采集已加载内容，成功后按设置关闭本次新开的标签页。');
 if(i.state==='queued_capture')return t('读取任务已排队，可随时停止。');
 if(i.state==='opening_browser')return t('读取任务已提交，正在启动专用浏览器。窗口打开后会提示你登录。');
 if(i.state==='waiting_login')return t('普通 Chrome 已启动。请在该窗口中登录 ChatGPT 并打开目标会话，然后回到这里点击「我已登录，开始读取」。确认后直接从这个浏览器实例读取，窗口会保持打开。');
 if(i.state==='confirming_login')return t('后台已收到登录确认，正在连接原浏览器实例，窗口保持打开。');
 if(i.state==='waiting_browser_close')return t('登录确认已收到。专用浏览器仍占用配置目录，请关闭该专用窗口，程序会等待并继续；登录资料会保留。');
 if(i.state==='reading')return i.error||t('已确认登录，正在识别目标会话消息。');
 if(i.user_context&&!i.text&&!i.summary&&i.state!=='error')return t('已按你提供的说明归档，原链接也已保留；尚未读取网页正文。')+(i.state==='processing'?t('正在根据说明整理摘要。'):'');
 if(i.state==='needs_content'&&i.addition_count)return i.summary?t('已整理这份资料：\n\n')+i.summary:t('追加资料已保存，可打开归档查看；原网页正文尚未读取。');
 if(i.state==='needs_content')return i.url?t('这条资料目前只收藏了链接，还没有读到正文，因此尚未生成总结。')+(!StellarI18n.language.startsWith('zh')?' ':'')+(canReadChatGPT(i.url)?t('点击下方按钮重新读取；长对话默认只读取最近最多 20 轮，无需加载全部历史。可在「模型与设置」切换范围，需要登录时程序会提示。'):t('可点击「浏览器读取网页」登录并采集已加载内容，也可用扩展或手动补充正文。')):t('原件已保存，但暂未取得正文。')+(i.error?t('原因：')+i.error:t('请在资料详情中查看解析状态。'))+t(' 可打开资料后重新解析原文件，或手动补充正文。');
 if(i.state==='error')return t('正文已保存并建立检索索引，但自动总结失败了。具体原因在资料详情中，可以重新整理。');
 if(i.summary)return t('已整理这份资料：\n\n')+i.summary;
 if(!result.created&&!result.updated)return t('正文已在知识库中。')+(i.state==='processing'?t('正在生成总结，请稍候。'):t('尚未生成总结，可点击资料中的「重新整理」。'));
 return t('已存入知识库，正文现在就可以检索。')+(['zh','zh-Hant','ja'].includes(StellarI18n.language)?'':' ')+($('#auto-ai').checked?t('我会继续在后台整理摘要和主题，结果会更新在下方。'):t('自动整理已关闭，之后可以在资料详情中生成摘要。'))}

function updateInputMode(){
 const mode=$('#input-mode').value,archive=$('#archive-only').checked===true,note=mode==='note',library=mode==='library',dialogue=mode==='auto'&&hasKnowledgeContext();
 $('#message-input').placeholder=t(archive||note?'归档模式：输入要保存的文字或添加附件…':library||dialogue?'继续提问、补充条件或纠正上一条回答…':'发送消息、粘贴图片或链接，或拖入文件…');
 $('#composer-hint').textContent=t(archive?'仅归档已开启：当前消息只保存，不会回答。关闭此开关可继续对话。':note?'归档模式：当前文字保存为笔记，不进行问答。':mode==='group'?'组合归档：本次文字、链接和附件保存为一份资料。':library?'知识库对话：结合最近对话检索已存资料，回答附来源。只发送链接或附件会直接归档。':dialogue?'对话进行中：可以继续追问。写明日期的生日备注会自动归档。':'自动识别：开始问答后持续对话；普通资料和命令可归档，不会执行命令。');
 if(!archive&&(library||mode==='auto')&&latestStatus?.capabilities?.note_intent){
  $('#composer-hint').textContent+=' '+t('明确的安排和偏好会自动归档，可撤销。');
 }
 $('#composer-hint').classList.toggle('archive-mode-hint',archive||note);
 $('#resume-conversation').hidden=!(archive||note);
 $('#send-button').title=t(archive||note?'仅保存当前消息，不进行问答':'发送 (Enter)');
}
function restoreInputMode(){
 const mode=currentChat()?.inputMode;
 $('#archive-only').checked=false;$('#input-mode').value=['auto','library','group','ask','note'].includes(mode)?mode:'auto';updateInputMode();
}
$('#input-mode').onchange=()=>{inputModeTouched=true;if(['library','ask'].includes($('#input-mode').value))$('#archive-only').checked=false;const chat=currentChat();if(chat){chat.inputMode=$('#input-mode').value;chat.updated=Date.now();saveChats()}updateInputMode()};
$('#archive-only').onchange=updateInputMode;
$('#resume-conversation').onclick=()=>{$('#archive-only').checked=false;$('#input-mode').value='library';$('#input-mode').onchange();$('#message-input').focus()};
function knowledgeHistory(chat,current){
 const turns=[];
 for(let i=0;i<chat.messages.indexOf(current);i++){
  const question=chat.messages[i],answer=chat.messages[i+1];
  if(isContextStatement(question.text)&&((chat.contextIgnored||[]).includes(question.id)||(chat.contextReset&&i<=chat.messages.findIndex(m=>m.id===chat.contextReset))))continue;
  if(question.role==='user'&&answer?.role==='assistant'&&(question.knowledgeQuestion||!answer.archiveOnly&&answer.sources?.length)&&!answer.pending&&!answer.error&&!answer.localReply&&!isSocialMessage(question.text))
   turns.push({question:(chat.contextEdits?.[question.id]||question.text).slice(0,2000),answer:answer.text.slice(0,4000),source_ids:[...new Set(answerSources(answer).map(s=>s.item_id))].slice(0,12)});
 }
 const recent=turns.slice(-6);
 if(!recent.some(turn=>turn.source_ids.length)){const anchor=turns.findLast(turn=>turn.source_ids.length);if(anchor)return [anchor,...recent.slice(-5)]}
 return recent;
}
function isContextStatement(text){return /(?:这(?:张|份|个).*(?:就是|属于|为准|判断)|(?:按|依据|利用|用)这.*(?:判断|为准|即可|就行)|对象是|不是.{1,30}而是|以后(?:都|请)|每(?:天|周).*(?:按|用|执行)|改为|更正为|确认.{1,30}(?:是|属于))/i.test(text||'')}
function rememberedContext(chat,current){
 if(!chat)return [];
 const messages=chat.messages||[],end=current?messages.indexOf(current):messages.length,start=chat.contextReset?messages.findIndex(m=>m.id===chat.contextReset)+1:0;
 let cited=[];const claims=[],ignored=new Set(chat.contextIgnored||[]);
 for(const message of messages.slice(Math.max(0,start),end)){
  if(message.role==='assistant'&&answerSources(message).length)cited=[...new Set(answerSources(message).map(s=>s.item_id))].slice(0,3);
  if(message.role==='user'&&!ignored.has(message.id)&&message.knowledgeQuestion&&message.text.length<=1000&&isContextStatement(message.text))claims.push({id:message.id,statement:chat.contextEdits?.[message.id]||message.text,source_ids:[...cited]});
 }
 return claims.slice(-12);
}
function renderConversationBasis(chat){
 const target=$('#conversation-basis'),claims=rememberedContext(chat),draft=basisDraft?.chatId===chat?.id?basisDraft:null;
 const key=JSON.stringify([chat?.id,claims,draft?.id,StellarI18n.language]);if(target._basisKey===key)return;
 const wasOpen=!!target.querySelector('details')?.open;target._basisKey=key;
 target.innerHTML=claims.length?`<details ${wasOpen||draft?'open':''}><summary>${esc(t('本轮对话依据'))} (${claims.length})</summary><small>${esc(t('以下是你明确说明的条件，不代表已核实的资料事实。'))}</small>${claims.map(c=>draft?.id===c.id?`<form class="basis-editor" data-basis-form><textarea maxlength="1000" rows="2" aria-label="${esc(t('编辑对话条件'))}">${esc(draft.text)}</textarea><div><button type="submit">${esc(t('保存条件'))}</button><button type="button" data-basis-cancel>${esc(t('取消'))}</button></div></form>`:`<div class="basis-row"><p>${esc(c.statement)}</p><div><button type="button" data-basis-edit="${esc(c.id)}">${esc(t('编辑'))}</button><button type="button" data-basis-remove="${esc(c.id)}">${esc(t('移除'))}</button></div></div>`).join('')}<button class="secondary" id="clear-conversation-basis">${esc(t('清除对话依据'))}</button></details>`:'';
 const live=()=>conversations.find(c=>c.id===chat?.id);
 const commit=()=>{const value=live();if(!value)return;value.updated=Math.max(Date.now(),(value.updated||0)+1);saveChats();target._basisKey=null;renderConversationBasis(value)};
 target.querySelectorAll('[data-basis-edit]').forEach(button=>button.onclick=()=>{const claim=claims.find(c=>c.id===button.dataset.basisEdit);basisDraft={chatId:chat.id,id:claim.id,text:claim.statement};renderConversationBasis(live());target.querySelector('textarea').focus()});
 target.querySelectorAll('[data-basis-remove]').forEach(button=>button.onclick=()=>{const value=live();if(!value)return;value.contextIgnored=[...new Set([...(value.contextIgnored||[]),button.dataset.basisRemove])];if(value.contextEdits)delete value.contextEdits[button.dataset.basisRemove];commit()});
 const form=target.querySelector('[data-basis-form]');
 if(form){const input=form.querySelector('textarea');input.oninput=()=>{basisDraft.text=input.value};form.onsubmit=event=>{event.preventDefault();const text=input.value.trim();if(!text){toast(t('条件不能为空，可选择移除。'));return}const value=live();if(!value)return;value.contextEdits={...value.contextEdits,[basisDraft.id]:text};basisDraft=null;commit();toast(t('条件已更新，下次提问生效。'))};form.querySelector('[data-basis-cancel]').onclick=()=>{basisDraft=null;renderConversationBasis(live())};input.onkeydown=event=>{if(event.key==='Escape'){event.preventDefault();basisDraft=null;renderConversationBasis(live())}}}
 const button=target.querySelector('#clear-conversation-basis');if(button)button.onclick=()=>{const value=live();if(!value)return;value.contextReset=value.messages.at(-1)?.id;value.contextIgnored=value.messages.filter(m=>m.role==='user').map(m=>m.id);value.contextEdits={};basisDraft=null;commit()};
}
function isSocialMessage(text){
 const value=String(text||'').toLowerCase().replace(/[\s,，。.!！?？~～]+/g,'');
 return /^(?:(?:你好|您好|嗨|哈喽|哈啰|嘿|hello|hi|hey)(?:呀|啊|哦|喔|哈|啦)?|早上好|早安|中午好|下午好|晚上好|在吗|你在吗|谢谢(?:你|您|啦|呀|啊|了)?|多谢|感谢|辛苦了|thanks|thankyou)$/.test(value);
}
function questionProgress(message){
 const p=activeQuestion?.messageId===message.id?activeQuestion.progress:message.questionProgress;if(!message.pending||!p)return '';
 const labels={connecting:'正在连接本地服务…',preparing:'正在读取对话上下文…',queued:'正在等待问答模型空闲…',planning:'正在理解问题，规划检索或直接回复…',retrieving:'正在搜索知识库…',images:'已找到相关资料，正在准备原图核对…',answering:'正在结合资料与对话生成回答…',approval:'正在等待确认模型服务…',expanding:'正在补读相关章节和相邻内容…',done:'回答已生成，正在接收结果…',error:'正在等待请求结果…'};
 const elapsed=Math.max(0,Math.floor((Date.now()-p.started)/1000));
 const stopping=activeQuestion?.messageId===message.id&&activeQuestion.cancelRequested;
 const note=p.offline?'暂时无法获取进度，仍在等待回答。':elapsed>=8&&['planning','answering'].includes(p.stage)?'正在等待模型返回，耗时受模型服务和网络影响。':'';
 const excerpts=(p.excerpts||[]).map(s=>`<blockquote><button type="button" class="source-view" data-id="${esc(s.item_id)}" data-source-snippet="${esc(s.text)}" data-source-origin="${esc(JSON.stringify(s.origin||{}))}">${esc(s.title)}</button><div>${esc(s.text)}</div></blockquote>`).join('');
 return `<div class="question-progress" role="status" aria-live="polite"><p>${esc(t(stopping?'正在停止…':labels[p.stage]||labels.connecting))}</p><small>${esc(t('已等待'))} ${elapsed} ${esc(t('秒'))}${p.count?` · ${esc(t('相关资料'))} ${Number(p.count)}`:''}</small>${excerpts?`<div class="question-excerpts"><small>${esc(t('检索到的原文'))}</small>${excerpts}</div>`:''}${note?`<p class="muted">${esc(t(note))}</p>`:''}${activeQuestion?.messageId===message.id?`<button type="button" class="question-stop" data-cancel-question="${activeQuestion.id}" ${stopping?'disabled':''}>${esc(t(stopping?'正在停止…':'停止回答'))}</button>`:''}${p.partial?`<p class="muted">${esc(t('回答生成中，内容尚未核对完成。'))}</p><div class="streaming-answer">${esc(p.partial)}</div>`:''}</div>`;
}
function watchQuestionProgress(chat,message,progressId){
 let stopped=false,pollTimer,tickTimer;if(!message.sources?.length)message.text='';message.questionProgress={stage:'connecting',started:Date.now()};if(activeQuestion)activeQuestion.progress=message.questionProgress;
 const render=()=>{if(!stopped&&chat.id===activeId)renderChat(false)};
 const poll=async()=>{
  try{
   const state=await api('/api/ask/progress',{progress_id:progressId});
   if(stopped)return;
   if(state.stage!=='connecting'||message.questionProgress.stage==='connecting')Object.assign(message.questionProgress,{stage:state.stage,count:state.count});
   message.questionProgress.excerpts=state.excerpts;message.questionProgress.offline=false;if(typeof state.partial==='string')message.questionProgress.partial=state.partial;
  }catch(e){if(!stopped)message.questionProgress.offline=true}
  if(!stopped){render();pollTimer=setTimeout(poll,700)}
 };
 render();if(!latestStatus?.capabilities?.reconnectable_questions)pollTimer=setTimeout(poll,250);tickTimer=setInterval(render,1000);
 return ()=>{stopped=true;clearTimeout(pollTimer);clearInterval(tickTimer);delete message.questionProgress};
}
function jobResponse(message){return {answer:message.text,sources:message.sources||[],catalog:message.catalog,timings:message.timings,answer_evidence:message.answerEvidence,retrieval_notice:message.retrievalNotice||'',local_reply:message.localReply}}
async function receiveQuestionJob(chat,message,request){
 while(true){
  let retryDelay=700;
  try{
   const data=await api('/api/ask/job',{progress_id:request.id,chat_id:chat.id,message_id:message.id,wait:true});
   if(data.waited)retryDelay=50;
   Object.assign(request.progress,data.progress,{excerpts:data.progress.excerpts,offline:false,started:Date.now()-(data.progress.elapsed_seconds||0)*1000});
   if(data.message.requestState!=='running'){
    updateMessage(chat,message,data.message);
    if(data.message.requestState==='done'||data.message.sources?.length)return jobResponse(data.message);
    const error=Error(data.message.text);error.terminal=true;error.cancelled=data.message.requestState==='cancelled';throw error;
   }
   if(chat.id===activeId)renderChat(false);
  }catch(error){
   if(error.status||error.terminal||error.cancelled){if(error.cancelledReview||error.status===400)void api('/api/ask/cancel',{progress_id:request.id}).catch(()=>{});throw error;}
   request.progress.offline=true;
  }
  await new Promise(resolve=>setTimeout(resolve,retryDelay));
 }
}
async function askWithProgress(chat,message,payload){
 const request={id:uid().replace(/-/g,''),chatId:chat.id,messageId:message.id,cancelRequested:false};
 activeQuestion=request;const stop=watchQuestionProgress(chat,message,request.id);
 try{
  let data;
  if(latestStatus?.capabilities?.reconnectable_questions){
   await sharedChatSaves;
   await api('/api/ask/start',{...payload,progress_id:request.id,chat_id:chat.id,message_id:message.id,question_id:message.questionId});
   updateMessage(chat,message,{requestId:request.id,requestState:'running'});
   data=await receiveQuestionJob(chat,message,request);
  }else data=await api('/api/ask',{...payload,library_chat:true,progress_id:request.id});
  if(request.cancelRequested&&!data.sources?.length)throw Error(t('问答已停止。'));
  return data;
 }catch(error){if(request.cancelRequested){const stopped=Error(t('问答已停止，可重试。'));stopped.cancelled=true;throw stopped}throw error}
 finally{stop();if(activeQuestion===request)activeQuestion=null}
}
function resumeQuestionJobs(){
 if(activeQuestion||sending||!latestStatus?.capabilities?.reconnectable_questions)return;
 const chat=[currentChat(),...conversations].find(c=>c?.messages.some(m=>m.pending&&m.requestState==='running'&&m.requestId));
 const message=chat?.messages.find(m=>m.pending&&m.requestState==='running'&&m.requestId);if(!message)return;
 const request={id:message.requestId,chatId:chat.id,messageId:message.id,cancelRequested:false};
 activeQuestion=request;sending=true;updateSend();const stop=watchQuestionProgress(chat,message,request.id);
 void receiveQuestionJob(chat,message,request).catch(error=>{updateMessage(chat,message,{text:message.sources?.length?message.text:error.message,pending:false,error:!message.sources?.length&&!error.cancelled,retryable:!message.sources?.length})}).finally(()=>{stop();if(activeQuestion===request)activeQuestion=null;sending=false;updateSend();void refresh()});
}
function answerTiming(message){
 const timing=message.timings;if(!timing||!Number.isFinite(Number(timing.total_seconds)))return '';
 const seconds=key=>Math.max(0,Number(timing[key])||0).toFixed(1);
 if(timing.cache_hit)return `<details class="answer-timing"><summary>${esc(t('复用近期回答'))} · ${seconds('total_seconds')} ${esc(t('秒'))}</summary><p>${esc(t('问题与资料未变化，可点击重新核对强制生成。'))}</p></details>`;
 if(timing.document_birthday)return `<details class="answer-timing"><summary>${esc(t('直接读取归档'))} · ${seconds('total_seconds')} ${esc(t('秒'))}</summary><p>${esc(t('出生日期由原件中与姓名对应的身份证字段推得。'))}</p></details>`;
 if(timing.birthday_match)return `<details class="answer-timing"><summary>${esc(t('直接读取归档'))} · ${seconds('total_seconds')} ${esc(t('秒'))}</summary><p>${esc(t('生日日期来自归档原文。'))}</p></details>`;
 if(timing.archive_match)return `<details class="answer-timing"><summary>${esc(t('直接读取归档'))} · ${seconds('total_seconds')} ${esc(t('秒'))}</summary><p>${esc(t('安排内容一致，直接读取当前归档，未调用模型。'))}</p></details>`;
 if(timing.local_reply)return `<details class="answer-timing"><summary>${esc(t('本地即时回复'))} · ${seconds('total_seconds')} ${esc(t('秒'))}</summary><p>${esc(t('未调用模型，也未检索知识库。'))}</p></details>`;
 const labels=[['queue_seconds','排队'],['planning_seconds','检索规划'],['retrieval_seconds','本地检索'],['expansion_seconds','补读上下文'],['image_seconds','准备图片'],['answer_seconds','模型回答']];
 return `<details class="answer-timing"><summary>${esc(t('本次用时'))} ${seconds('total_seconds')} ${esc(t('秒'))}</summary><p>${labels.map(([key,label])=>esc(t(label))+' '+seconds(key)+'s').join(' · ')}</p>${timing.expanded_passages?`<p>${esc(t('本次补读片段'))}: ${Number(timing.expanded_passages)}</p>`:''}${timing.image_cache_hit?`<p>${esc(t('复用已准备的核对图片，仍交由模型检查。'))}</p>`:''}${timing.fast_followup?`<p>${esc(t('本次直接沿用已引用资料，省去检索规划请求。'))}</p>`:''}</details>`;
}
function catalogPager(message){
 const c=message.catalog;if(!c)return '';
 return `<div class="catalog-pager"><small>${esc(t('关键词'))}: ${esc(c.queries.join(' / '))} · ${c.total?c.offset+1:0}–${Math.min(c.total,c.offset+c.limit)} / ${c.total}</small><button class="secondary" data-catalog="${esc(message.id)}" data-offset="${Math.max(0,c.offset-c.limit)}" ${c.offset===0?'disabled':''}>${esc(t('上一页'))}</button><button class="secondary" data-catalog="${esc(message.id)}" data-offset="${c.offset+c.limit}" ${c.offset+c.limit>=c.total?'disabled':''}>${esc(t('下一页'))}</button></div>`;
}
function bindCatalogPages(boundChat){
 $('#messages').querySelectorAll('[data-catalog]').forEach(button=>button.onclick=async()=>{
  const chat=conversations.find(c=>c.id===boundChat.id);if(!chat)return;
  const message=chat.messages.find(m=>m.id===button.dataset.catalog);if(!message?.catalog)return;
  button.disabled=true;
  try{await sharedChatSaves;const data=await api('/api/library/catalog',{chat_id:chat.id,message_id:message.id,request_id:message.requestId,request_version:message.requestVersion||0,queries:message.catalog.queries,offset:Number(button.dataset.offset),limit:message.catalog.limit});updateMessage(chat,message,{text:data.answer,sources:data.sources,catalog:data.catalog,...(data.request_version?{requestVersion:data.request_version}:{})})}catch(error){toast(error.message);button.disabled=false}
 });
}
function bindRechecks(boundChat){
 $('#messages').querySelectorAll('[data-recheck]').forEach(button=>button.onclick=async()=>{
  const chat=conversations.find(c=>c.id===boundChat.id);if(!chat)return;
  if(sending)return;
  const message=chat.messages.find(m=>m.id===button.dataset.recheck),question=chat.messages.find(m=>m.id===message?.questionId);if(!question)return;
  const previous={text:message.text,sources:message.sources,catalog:message.catalog,timings:message.timings,answerEvidence:message.answerEvidence,error:message.error,retryable:message.retryable};
  sending=true;updateSend();updateMessage(chat,message,{pending:true,error:false,retrievalNotice:''});
  try{const data=await askWithProgress(chat,message,{question:question.text,history:knowledgeHistory(chat,question),context:rememberedContext(chat),force_refresh:true});if($('#message-input').value===question.text){$('#message-input').value='';resizeInput()}updateMessage(chat,message,{text:data.answer,sources:data.sources,catalog:data.catalog||null,timings:data.timings,answerEvidence:data.answer_evidence,retrievalNotice:data.retrieval_notice||'',pending:false,error:false,retryable:false})}
  catch(error){updateMessage(chat,message,{...previous,pending:false,retrievalNotice:t('重新核对未完成，保留上次回答。')+' '+error.message})}
  finally{sending=false;updateSend()}
 });
}
function answerSources(message,requireCitation=false){
 const sources=message.sources||[],numbers=[...String(message.text||'').matchAll(/\[(\d{1,3})\]|【(\d{1,3})】/g)].map(match=>Number(match[1]||match[2]));
 return numbers.length||requireCitation?sources.filter(source=>numbers.includes(source.number)):sources;
}
function hasKnowledgeContext(){
 const chat=currentChat();
 // Conversation intent is persistent. A declarative clarification, a failed
 // answer, or an older mistakenly archived reply cannot turn it into a note.
 return !!chat&&(chat.dialogueActive===true||(chat.messages||[]).some(message=>message.knowledgeQuestion||message.role==='assistant'&&!message.archiveOnly&&message.sources?.length>0));
}
function archiveInstruction(text){
 const lines=String(text||'').trim().split('\n'),first=lines[0]||'';
 const command=/^(?:(?:请帮我|麻烦|帮我|请)\s*)?(?:建档|建立档案|新建档案|存档|归档|收藏|保存|记录|记住|存下|存一下)(?=一下|这些|这段|以下|这个|这条|这份|我的|命令|笔记|[:：\s]|$)(?:一下)?[\s:：]*|^(?:(?:please|can you|could you)\s+)?(?:save|archive|store|remember|note(?:\s+down)?)\b[\s:：]*/i.exec(first);
 if(!command)return null;
 const title=(first.slice(command[0].length).trim()||lines.slice(1).find(line=>line.trim())||first).trim().slice(0,100);
 const content=[first.slice(command[0].length).trim(),...lines.slice(1)].join('\n').trim();
 return {title,content,reference:!content||/^(?:这(?:个|条|段|份)|以上|上述)(?:内容|安排|笔记|资料)?[。！!\s]*$/.test(content)};
}
function archiveNote(text,chat,current){
 const instruction=archiveInstruction(text);
 if(!instruction){const location=globalThis.StellarLocalPaths?.note(text);return location?{text,title:location.title}:{text}};
 if(!instruction.reference)return {text,title:instruction.title};
 const messages=chat.messages||[],end=current?messages.indexOf(current):messages.length;
 for(let i=end-1;i>=Math.max(0,end-12);i--){
  const message=messages[i];if(message.role!=='user')continue;
  const value=String(message.text||'').trim(),previous=archiveInstruction(value);
  if(previous?.reference)continue;
  if(!value||message.files?.length||message.images?.length||isSocialMessage(value)||/[?？]\s*$/.test(value))break;
  if(value.length>20000)break;
  return {text:value,title:(previous?.title||value.split('\n').find(line=>line.trim())||'').slice(0,100),...(message.createdAt?{note_reference:message.createdAt}:{})};
 }
 throw Error(t('没有找到可建档的上一条文字，请在“建档：”后附上要保存的内容。'));
}
function bindArchiveRecovery(chat){
 $('#messages').querySelectorAll('[data-restore-duplicate]').forEach(button=>button.onclick=async()=>{
  const message=chat.messages.find(value=>value.id===button.dataset.restoreDuplicate),item=message?.trashedDuplicate;
  if(!item||sending||message.restoringDuplicate||!/^[a-f0-9]{32}$/.test(item.id))return;
  sending=true;message.restoringDuplicate=true;button.disabled=true;updateSend();
  try{
   await api('/api/trash/'+item.id+'/restore',{expected_updated:item.updated,expected_trashed_at:item.trashed_at});
   const restored=await api('/api/items/'+item.id);await refresh();
   updateMessage(chat,message,{text:t('已恢复原归档，保留原建档时间。')+'\n\n'+archiveReply({item:restored,created:false}),items:[item.id],archiveOnly:true,trashedDuplicate:null,error:false,restoringDuplicate:false});
   const original=chat.messages.find(value=>value.id===message.questionId);
   if(original&&$('#message-input').value.trim()===original.text.trim()){$('#message-input').value='';resizeInput()}
  }catch(error){toast(error.message)}
  finally{sending=false;message.restoringDuplicate=false;renderChat(false);updateSend()}
 });
}
const inputLinkPattern=/https?:\/\/[^\s<>"，。！？；）)]+/gi;
function isBirthdayNote(text){
 const value=text.trim();
 if(/[?？\n]|是不是|是否|有没有|记得|确认|核实|查询|查查|算算|算一下|帮我|请问|你知道|你说|如果|假如|假设/.test(value))return false;
 const date=/^(?:农历|阴历|公历|阳历|新历)?\s*(?:(?:\d{4}|[〇零一二三四五六七八九]{4})年\s*)?(?:闰?[\d一二三四五六七八九十正冬腊]{1,3}月\s*[\d初一二三四五六七八九十廿卅]{1,3}[日号]?|\d{4}[-/.]\d{1,2}[-/.]\d{1,2})[。！!]?$/;
 const fields=/^[\p{L}\p{N} ·]{0,40}?(?:出生日期|生日)\s*(?:[是在为]\s*)?[:：]?\s*(.+)$/u.exec(value);
 return !!fields&&date.test(fields[1]);
}
function resolveInputMode(text,mode,hasFiles=false,followup=false){
 if(mode==='library'){
  if(hasFiles&&!text.trim())return 'auto';
  if(!hasFiles&&text.trim()&&!text.replace(inputLinkPattern,'').trim())return 'auto';
 }
 // An explicit save request takes precedence over an ongoing conversation.
 if(['auto','library','ask'].includes(mode)&&archiveInstruction(text))return 'note';
 if(mode==='group'&&!hasFiles&&!/https?:\/\//i.test(text))return 'note';
 if(mode!=='auto')return mode;
 if(!hasFiles&&globalThis.StellarLocalPaths?.note(text))return 'note';
 const first=text.split('\n').find(line=>line.trim())?.trim()||'';
 if(!hasFiles&&isSocialMessage(text))return 'ask';
 if(!hasFiles&&/^(?:(?:请)?(?:列出|搜索)(?:所有|全部)?(?:包含|含有)[「“"]|(?:list|show) (?:all )?(?:records|items) containing ")/i.test(first))return 'ask';
 const question=/^(?:(?:请|请帮我|帮我)\s*)?(?:为什么|为何|怎么|如何|什么|哪些|请问|能否|是否|有没有|总结|分析|比较|查找|找一下|查下|查一下|解释|看看|看下|看一下|告诉我)|^(?:(?:please|can you|could you)\s+)?(?:what|how|why|which|where|when|who|is|are|do|does|can|could|should|would|summari[sz]e|analy[sz]e|compare|find|explain|describe|tell me|check|look at)\b/i.test(first);
 const command=/^\s*(?:```|[\[{]|(?:\$|PS>?)\s+|(?:sudo\s+)?(?:cd|tar|ssh|scp|rsync|curl|wget|python[\d.]*|pip[\d.]*|git|docker|kubectl|npm|npx|node|uv|conda|export|echo|ls|cat|find|awk|sed|rg|grep|chmod|mkdir|cp|mv|rm|powershell|cmd|Set-Location|Get-ChildItem|Compress-Archive)(?:\s|$))/im.test(text);
 if(command&&!question)return 'note';
 if(!question&&!hasFiles&&isBirthdayNote(text))return 'note';
 if(!hasFiles&&/(?:生日|出生日期)/.test(text)){
  if(/(?:生日|出生日期)[^。！？?\n]*(?:哪天|哪一天|几月几[日号]|什么时候|还[有剩]几天|多少天)/.test(text))return 'ask';
  if(!/^(?:今天|明天|昨天|祝你|祝愿|我想|准备)|(?:是|庆祝|庆贺|要过|去过).+生日/.test(text)&&/^[\p{L}\p{N}·]{1,40}\s*(?:的\s*)?(?:生日|出生日期)(?:呢)?[?？]?$/u.test(text.trim()))return 'ask';
 }
 if(followup&&!hasFiles&&!/https?:\/\//i.test(text))return 'ask';
 if(!hasFiles&&!/https?:\/\//i.test(text))return question||/[?？]\s*$|(?:是什么|有哪些|有什么|在哪里|怎么样|怎么办|吗|呢)[^\n]{0,24}$/.test(text)?'ask':'note';
 return mode;
}

// Keep knowledge questions separate from local note actions. Never feed a
// generated answer back as the text of a proposed note.
function noteHistory(chat,current){
 const turns=[],messages=chat.messages;
 for(let i=messages.indexOf(current)-1;i>=0&&turns.length<12;i--){
  const message=messages[i];
  if(message.role!=='user')continue;
  if(message.files?.length||(message.text||'').length>300)break;
  const reply=messages[i+1];
  turns.push({text:message.text,createdAt:message.createdAt,kind:reply?.noteKind,items:reply?.role==='assistant'?reply.items?.slice(0,10):[]});
 }
 return turns;
}
function noteActions(message){
 const actions=message.noteChoices;
 if(!Array.isArray(actions)||message.role!=='assistant')return '';
 return '<div class="archive-recovery">'+actions.map((action,index)=>
  '<button class="secondary" data-note-choice="'+esc(message.id)+'" data-option="'+index+'">'+esc(t(action.label))+'</button>'
 ).join('')+'</div>';
}
function showDecision(chat,message,result){
 const titles={saved:'已归档',lookup:'已归档',duplicate:'这份资料已经在知识库里了，可以直接打开查看。',found:'已确认归档',missing:'未找到对应的归档记录。',agenda:'已归档的安排',change:'请选择要确认的修改。',unclear:'无法确定是哪条记录，请补充日期或内容。',clarify:'要把这条消息保存到知识库吗？',dismiss:'未作更改',edited:'已修改',undone:'已移到回收站'};
 const choices=[],lines=[t(titles[result.kind])];
 if(result.day)lines.push(result.day);
 if(result.kind==='agenda'&&!result.total)lines.push(t(titles.missing));
 if(result.total>result.lines?.length)lines.push(result.lines.length+' / '+result.total);
 lines.push(...result.lines||[]);
 if(result.offer){
  lines.push(result.offer);
  choices.push({label:'确认归档',action:'save',text:result.offer,reference:result.reference});
 }
 if(result.options)for(const [i,option] of result.options.entries()){
  lines.push((i+1)+'. '+option.before+' → '+option.text);
  choices.push({label:t('确认修改')+(result.options.length>1?' '+(i+1):''),action:'edit',id:option.id,updated:option.updated,text:option.text});
 }
 if(choices.length)choices.push({label:'取消',action:'dismiss'});
 if(result.undo)choices.push({...result.undo,label:result.kind==='saved'?'撤销归档':'撤销修改'});
 updateMessage(chat,message,{text:lines.join('\n\n'),pending:false,error:false,items:result.items||[],noteKind:result.kind,noteChoices:choices.length?choices:null});
}
function bindNoteActions(chat){
 $('#messages').querySelectorAll('[data-note-choice]').forEach(button=>button.onclick=async()=>{
  if(sending||!chat||activeId!==chat.id)return;
  const message=chat.messages.find(m=>m.id===button.dataset.noteChoice);
  const option=message?.noteChoices?.[Number(button.dataset.option)];
  if(!option)return;
  sending=true;updateSend();
  try{
   const result=option.action==='dismiss'?{kind:'dismiss'}:await api('/api/note-intent',option);
   showDecision(chat,message,result);
  }catch(error){toast(error.message)}
  finally{sending=false;updateSend();await refresh().catch(()=>{})}
 });
}


$('#composer-form').onsubmit=async event=>{
 event.preventDefault();if(sending)return;const text=$('#message-input').value.trim(),files=[...attachedFiles],archiveOnly=$('#archive-only').checked===true;let mode=resolveInputMode(text,archiveOnly&&$('#input-mode').value==='ask'?'auto':$('#input-mode').value,files.length>0,hasKnowledgeContext());if(archiveOnly&&['ask','library'].includes(mode))mode='note';if(!text&&!files.length)return;
 if(mode==='library'&&files.length){toast(t('请先归档附件，再在知识库对话中提问。'));return}
 if(!token){toast(t('服务尚未连接，请稍后重试或刷新页面。'));return}
 const interpret=latestStatus?.capabilities?.note_intent&&!archiveOnly&&!files.length&&text.length<=300&&!text.includes('\n')&&
  ['auto','library'].includes($('#input-mode').value)&&!archiveInstruction(text)&&!text.includes('://')&&!globalThis.StellarLocalPaths?.note(text);
 let chat=currentChat();if(!chat){chat={id:uid(),title:(text||files[0]?.name||t('新对话')).slice(0,36),messages:[]};conversations.unshift(chat);activeId=chat.id}
 chat.inputMode=$('#input-mode').value;
 const userMessage=addMessage(chat,'user',text,{files:files.map(f=>f.name)});const response=addMessage(chat,'assistant',t('正在处理…'),{pending:true,items:[],questionId:userMessage.id});
 $('#message-input').value='';for(const file of files)releaseAttachment(file);attachedFiles=[];sending=true;renderAttachments();resizeInput();renderSidebar();$('#composer-status').textContent=t('正在处理…');
 const results=[],errors=[];
 try{
  if(interpret){
   const decision=await api('/api/note-intent',{text,recent:noteHistory(chat,userMessage)});
   if(decision.kind==='chat'){if(mode==='note')mode='ask'}
   else if(decision.kind!=='default'){
    const save={action:'save',text,reference:userMessage.createdAt};
    mode='note';
    const result=decision.kind==='record'?await api('/api/note-intent',save):decision;
    if(result.kind==='clarify')Object.assign(result,{offer:text,reference:userMessage.createdAt});
    showDecision(chat,response,result);
    return;
   }
  }

  if(mode==='library'||mode==='ask'&&!files.length&&!/https?:\/\//i.test(text)){
   chat.dialogueActive=true;
   updateMessage(chat,userMessage,{knowledgeQuestion:true});
   const data=await askWithProgress(chat,response,{question:text,history:knowledgeHistory(chat,userMessage),context:rememberedContext(chat,userMessage)});
   updateMessage(chat,response,{text:data.answer,sources:data.sources,retrievalNotice:data.retrieval_notice||'',answerEvidence:data.answer_evidence,localReply:data.local_reply===true,catalog:data.catalog||null,timings:data.timings||null,pending:false,error:false});return;
  }
  const urls=mode==='note'?[]:[...new Set(text.match(inputLinkPattern)||[])];
  const remaining=urls.length?text.replace(inputLinkPattern,'').trim():text;
  const grouped=files.some(file=>file.size>8*1024*1024)||mode==='group'||urls.length>1||files.length>1||files.some(isImageFile)||(files.length&&(text||mode==='ask'));
  if(grouped){
   const groupQuestion=remaining;
   const asking=!archiveOnly&&(mode==='ask'||mode==='auto'&&!!groupQuestion&&/[?？]|总结|分析|比较|查找|哪些|什么|如何|怎么|为何|是否|能否|解释|帮我|看看|\b(?:summari[sz]e|analy[sz]e|compare|find|which|what|how|why|explain|describe|please)\b/i.test(groupQuestion));
   updateMessage(chat,response,{text:t('正在保存这组资料…')});
   const attachments=[];for(const file of files)attachments.push(await StellarUploads.encode(file,(name,percent)=>{$('#composer-status').textContent=t('正在上传：')+name+' '+percent+'%'}));
   const result=await api('/api/ingest',{text,attachments,links:urls,defer_summary:asking||archiveOnly,archive_only:archiveOnly});await StellarUploads.cleanup(attachments);results.push(result);response.items.push(result.item.id);
   updateMessage(chat,userMessage,{images:(result.item.attachments||[]).filter(file=>file.media.startsWith('image/')).map(file=>({item_id:result.item.id,id:file.id,name:file.name}))});
   if(result.created===false&&result.updated===false)response.reusedItemIds=[result.item.id];
   await refresh();response.archiveOnly=!asking;
   let answer=archiveReply(result);
   if(asking){if(urls.length){updateMessage(chat,response,{text:t('链接已归为一档，正在读取可访问的来源…')});const deadline=Date.now()+180000;while(Date.now()<deadline){const item=await api('/api/items/'+result.item.id);if(!item.append_busy)break;await new Promise(resolve=>setTimeout(resolve,500))}if((await api('/api/items/'+result.item.id)).append_busy)throw Error(t('链接仍在后台读取，资料已保存，可稍后在归档中查看。'))}updateMessage(chat,response,{text:t('已归档，正在结合本次文字与附件回答…')});const data=await api('/api/ask',{question:groupQuestion||t('请概览本次链接、图片和附件'),item_ids:[result.item.id]});answer=data.answer;response.sources=data.sources;response.answerEvidence=data.answer_evidence}
   updateMessage(chat,response,{text:answer,pending:false,error:false});return;
  }
  for(const file of files){updateMessage(chat,response,{text:t('正在归档「')+file.name+'」…'});try{const result=await api('/api/ingest',{filename:file.name,data:await readFile(file),archive_only:archiveOnly});results.push(result);response.items.push(result.item.id)}catch(e){if(!text&&files.length===1)throw e;errors.push(file.name+'：'+e.message)}}
  for(const url of urls){updateMessage(chat,response,{text:t('正在保存链接…')});try{const result=await api('/api/ingest',{url,context:remaining,archive_only:archiveOnly});results.push(result);response.items.push(result.item.id)}catch(e){errors.push(url+'：'+e.message)}}
  if(mode==='note'&&text){const note=archiveNote(text,chat,userMessage);const result=await api('/api/ingest',{...note,archive_only:archiveOnly});results.push(result);response.items.push(result.item.id)}
  await refresh();
  // Commands and declarative text are notes; explicit questions use retrieval.
  const shouldAsk=!archiveOnly&&mode!=='note'&&text&&(mode==='ask'||!urls.length&&!files.length||/[?？]|总结|分析|比较|查找|找一下|哪些|什么|如何|\b(?:summari[sz]e|analy[sz]e|compare|find|which|what|how|why)\b/i.test(remaining));
  response.reusedItemIds=results.filter(result=>result.created===false&&result.updated===false).map(result=>result.item.id);
  response.archiveOnly=!shouldAsk&&results.length>0&&!errors.length;
  let answer=results.map(archiveReply).filter((v,i,a)=>a.indexOf(v)===i).join('\n\n');
  if(shouldAsk){updateMessage(chat,response,{text:(answer?answer+'\n\n':'')+t('正在检索知识库，整理答案…')});const data=await api('/api/ask',{question:remaining||text});answer+=(answer?'\n\n':'')+data.answer;response.sources=data.sources;response.answerEvidence=data.answer_evidence}
  if(errors.length)answer+=(answer?'\n\n':'')+t('以下资料未能保存：\n')+errors.join('\n');
  updateMessage(chat,response,{text:answer||t('已处理。'),pending:false,error:errors.length>0&&!results.length});
 }catch(e){globalThis.StellarUploads?.abandon(files);if((files.length||text)&&!results.length&&activeId===chat.id&&!$('#message-input').value&&!attachedFiles.length){attachedFiles=files;$('#message-input').value=text;renderAttachments();resizeInput()}updateMessage(chat,response,{text:e.trashedDuplicate?t('相同资料已在回收站。可恢复原归档，原建档时间和内容会保留；本次输入尚未另存。'):(results.length?t('已保存 ')+results.length+t(' 份资料。\n\n'):'')+(e.cancelled?'':t('本次处理未完成：'))+e.message,trashedDuplicate:e.trashedDuplicate||null,pending:false,error:!e.cancelled&&!e.trashedDuplicate,retryable:!e.trashedDuplicate&&(mode==='library'||mode==='ask'&&!files.length)})}
 finally{sending=false;$('#composer-status').textContent='';updateSend();$('#message-input').focus();await refresh().catch(()=>{})}
};
function canRefreshDetail(id){
 return Boolean(id&&id===selectedId&&$('#detail-dialog').open&&!$('#pdf-reader')?.open&&!$('#detail-edit')&&
  !document.activeElement?.matches?.('#note-text')&&(!$('#title-editor')||$('#title-editor').hidden)&&
  (!$('#tag-editor')||$('#tag-editor').hidden)&&!StellarNotes.isDirty(id)&&!globalThis.StellarAttachmentOrder?.isBusy(id));
}
let detailRequestRevision=0;
let detailReadingPosition=null;
function setDetailReading(expanded){
 const dialog=$('#detail-dialog'),button=$('#detail-reader-toggle'),body=dialog.querySelector('.archived-body');
 if(expanded===Boolean(detailReadingPosition))return;
 if(expanded){
  detailReadingPosition={dialog:dialog.scrollTop,body:body?.scrollTop||0};
  dialog.classList.add('expanded-reading');
  dialog.scrollTop=0;
 }else{
  dialog.classList.remove('expanded-reading');
  if(body)body.scrollTop=detailReadingPosition.body;
  dialog.scrollTop=detailReadingPosition.dialog;
  detailReadingPosition=null;
 }
 button.setAttribute('aria-expanded',String(expanded));
}
$('#detail-reader-edit').onclick=()=>$('#edit-content').click();
$('#detail-reader-toggle').onclick=()=>setDetailReading(!detailReadingPosition);
$('#detail-dialog').addEventListener('cancel',event=>{
 if(detailReadingPosition){event.preventDefault();setDetailReading(false);$('#detail-reader-toggle').focus({preventScroll:true})}
});
$('#detail-dialog').addEventListener('close',()=>setDetailReading(false));
function renderArchiveLinkActions(item){
 const archiveUrl=originalLink(item);
 $('#archive-link-actions').innerHTML=ui`${archiveUrl?ui`<a class="primary" href="${esc(archiveUrl)}" target="_blank" rel="noopener noreferrer">打开原链接 ↗</a><button class="secondary" id="copy-url">复制链接</button>`:''}<button type="button" class="secondary" id="edit-link">${esc(t(archiveUrl?'修改链接':'设置链接'))}</button>`;
 $('#edit-link').onclick=()=>editArchiveLink(item);
 if($('#copy-url'))$('#copy-url').onclick=()=>navigator.clipboard.writeText(item.custom_url||item.url).then(()=>toast(t('链接已复制'))).catch(()=>toast(t('复制失败，请从原链接复制')));
}
function editArchiveLink(item){
 const dialog=$('#link-dialog'),form=$('#link-editor'),input=$('#archive-url'),error=$('#link-error');
 const save=form.querySelector('[type=submit]'),cancel=$('#cancel-link');
 input.value=item.custom_url||item.url||'';error.textContent='';
 dialog.showModal();input.focus();input.select();
 cancel.onclick=()=>dialog.close();
 dialog.onclose=()=>{
  if(!dialog.open&&selectedId===item.id&&$('#detail-dialog').open&&
     (document.activeElement===document.body||document.activeElement===$('#detail-dialog'))){
   $('#edit-link')?.focus({preventScroll:true});
  }
 };
 dialog.oncancel=event=>{if(save.disabled)event.preventDefault()};
 form.onsubmit=async event=>{
  event.preventDefault();
  if(save.disabled)return;
  const url=input.value.trim();
  try{
   if(url&&!originalLink({url}))throw Error(t('请输入 http 或 https 网页链接'));
   save.disabled=cancel.disabled=input.disabled=true;
   await api('/api/items/'+item.id+'/link',{url,expected_url:item.custom_url||'',edit_context:item.link_edit_context});
   if(selectedId===item.id&&$('#archive-link-actions')){
    ++detailRequestRevision;
    renderArchiveLinkActions({...item,custom_url:url});
   }
   dialog.close();toast(t('链接已保存'));
   void refresh().catch(e=>toast(e.message));
  }catch(e){error.textContent=e.message}
  finally{save.disabled=cancel.disabled=input.disabled=false;if(dialog.open)input.focus()}
 };
}
async function detail(id,recordView=false,background=false){
 const revision=++detailRequestRevision;
 if(selectedId!==id&&!StellarDrafts.isFlushing()&&!await StellarDrafts.flush())return;
 const item=await api('/api/items/'+id);
 if(revision!==detailRequestRevision||globalThis.StellarArchiveActions?.isDeleted(id))return;
 if(background&&(!canRefreshDetail(id)||item.updated===detailVersion))return;
 if(recordView)void api('/api/items/'+id+'/view',{}).catch(()=>{});
 const visionOpen=selectedId===id&&$('#detail-dialog').open?$('.archive-vision-reading')?.open:undefined;
 const restoreLinkFocus=selectedId===id&&document.activeElement?.id==='edit-link';
 const restoreReading=selectedId===id&&$('#detail-dialog').open?globalThis.StellarBundles?.preserveReading($('#detail-dialog')):null;
 if(selectedId!==id)setDetailReading(false);
 selectedId=id;detailVersion=item.updated;
 $('#detail-content').innerHTML=ui`<h1><span class="reader-item-title">${esc(item.title)}</span><button type="button" id="edit-title" class="detail-title-button" title="点击修改标题" ${item.state==='processing'||isReading(item)?'disabled':''}>${esc(item.title)} <span aria-hidden="true">✎</span></button></h1><form id="title-editor" hidden><label for="rename-title">修改标题</label><input id="rename-title" maxlength="300" required><div class="detail-actions"><button class="primary" id="save-title" type="submit">保存标题</button><button class="secondary" id="cancel-title" type="button">取消</button></div></form><p>${esc(displayCategory(item.category))} · ${date(item.created)} · ${itemState(item)}</p><div class="tags editable-tags" aria-label="资料标签">${item.tags.map((tag,index)=>`<span class="tag"><span>${esc(tag)}</span><button type="button" data-remove-tag="${index}" aria-label="${esc(t('删除标签：')+tag)}" title="${esc(t('删除标签：')+tag)}">×</button></span>`).join('')}<button type="button" id="add-tag" class="tag-add">＋ 添加标签</button></div><form id="tag-editor" hidden><label for="tag-input">新标签</label><div class="tag-entry"><input id="tag-input" maxlength="60" placeholder="输入标签，按 Enter 添加" autocomplete="off"><button type="submit" class="primary" id="save-tag">添加</button><button type="button" class="secondary" id="cancel-tag">取消</button></div><p class="muted">标签参与搜索；手动修改后，重新整理会保留这些标签。</p></form><div class="detail-actions">${item.can_open_file?ui`<button type="button" class="secondary" data-editor-path="/api/items/${id}/editor" data-editor-action="open">默认程序打开</button>`:""}<span id="archive-link-actions"></span>${item.filename?ui`<a class="secondary" href="/api/items/${id}/file">下载原文件</a><button class="secondary" id="reparse-file" ${item.summary_progress?.active||item.state==='processing'?'disabled':''}>重新解析原文件</button>`:''}${/\.pdf$/i.test(item.filename||'')?ui`<a class="secondary" id="open-pdf-browser" href="/api/items/${id}/preview" target="_blank" rel="noopener noreferrer">浏览器打开 PDF ↗</a>${item.text?.trim()?ui`<button class="secondary" id="full-pdf-summary" ${item.summary_progress?.active||item.state==='processing'?'disabled':''}>生成全文摘要</button>`:''}`:''}${item.can_open_file?ui`<button type="button" class="secondary" data-editor-path="/api/items/${id}/editor" data-editor-action="reveal">在文件夹中显示</button>${item.file_editing?ui`<button type="button" class="secondary" data-editor-path="/api/items/${id}/editor" data-editor-action="save" ${item.append_busy?'disabled':''}>保存修改回归档</button>`:''}`:''}<button class="secondary" id="append-material" ${item.append_busy?'disabled':''}>追加资料</button><button class="secondary" id="edit-content">补充 / 编辑正文</button><button class="secondary" id="retry-ai" ${item.state==='processing'||isReading(item)?'disabled':''}>重新整理</button></div>${item.can_open_file&&item.file_editing?ui`<p class="muted">先在外部程序保存，再点击保存修改回归档。修改前版本保留在本机，摘要不会自动重跑。</p>`:''}${StellarBundles.renderAll(item)}${item.error?`<p class="warning">${esc(captureErrorMessage(item.error))}</p>`:''}${captureControls(item)}${globalThis.StellarBundles?StellarBundles.render({...item,attachments:[]}):''}${item.user_context?ui`<h3>${esc(t(item.kind==='note'&&item.user_context.startsWith('【日期解析】')?'安排日期':'你的链接说明'))}</h3><div id="link-context" class="detail-text">${esc(item.user_context)}</div>`:''}${StellarNotes.render(item)}${globalThis.StellarCompanyAI?StellarCompanyAI.render(item):''}<div id="detail-summary-progress" class="summary-progress">${summaryProgress(item)}</div><h3>资料摘要</h3><div class="detail-text archive-summary-reading">${archiveSummaryText(item.summary||t('尚未生成 AI 摘要。正文和原件可独立保存、搜索及下载。'))}</div>${globalThis.StellarPDF?.sources(item)||''}${item.vision_text?ui`<h3>图片解读（AI 生成，请核对原图）</h3><details class="archive-vision-reading" ${(visionOpen??(item.vision_text.length<=200))?'open':''}><summary>${esc(t('查看图片解读'))}</summary><div class="archive-summary-reading">${archiveSummaryText(item.vision_text)}</div></details>`:''}${renderArchivedBody(item)}${globalThis.StellarAdditions?StellarAdditions.render(item):''}`;
 const cancelTitle=()=>{if(typeof titleSaving!=='undefined'&&titleSaving)return;StellarDrafts.cancel($('#title-editor'));$('#title-editor').hidden=true;$('#edit-title').hidden=false;$('#edit-content').disabled=isReading(item);$('#edit-title').focus()};
 globalThis.StellarLocalPaths?.bind($('.archived-body'),item,{api,toast});
 globalThis.StellarCompanyAI?.bind(item,{api,toast,onSaved:()=>detail(id)});
 StellarNotes.bind(item,{api,toast,onSaved:()=>{detailVersion=''},onAttachmentsSaved:async()=>{
  if(selectedId===id&&$('#detail-dialog').open&&!$('#detail-edit')&&$('#title-editor').hidden&&$('#tag-editor').hidden){const note=$('#note-text'),focused=document.activeElement===note,start=note.selectionStart,end=note.selectionEnd,scroll=$('#detail-dialog').scrollTop;await detail(id);if(focused){$('#note-text').focus({preventScroll:true});$('#note-text').setSelectionRange(start,end)}$('#detail-dialog').scrollTop=scroll}await refresh()
 }});
 if(item.group_links?.length){const readButton=document.createElement('button');readButton.id='read-group-links';readButton.className='secondary';readButton.textContent=t('重新读取本组链接');readButton.disabled=item.append_busy;readButton.onclick=()=>busy(readButton,async()=>{await api('/api/items/'+id+'/group-links',{});await detail(id);await refresh()});$('#append-material').parentElement.append(readButton)}
 if(globalThis.StellarAdditions){const options={api,toast,onSaved:async()=>{await detail(id);await refresh()}};$('#append-material').onclick=()=>StellarAdditions.open(item,{...options,autoAI:$('#auto-ai').checked});StellarAdditions.bind(item,options)}
 renderArchiveLinkActions(item);
 $('#add-tag').onclick=()=>{$('#tag-editor').hidden=false;$('#add-tag').hidden=true;$('#tag-input').focus()};
 const closeTagEditor=()=>{$('#tag-editor').hidden=true;$('#add-tag').hidden=false;$('#tag-input').value=''};
 $('#cancel-tag').onclick=closeTagEditor;
 $('#tag-input').onkeydown=event=>{if(event.key==='Escape'){event.preventDefault();event.stopPropagation();closeTagEditor()}};
 const saveTags=async tags=>{await api('/api/items/'+id+'/tags',{tags,expected_tags:item.tags});await detail(id);await refresh();toast(t('标签已保存，已更新搜索'))};
 $('#tag-editor').onsubmit=event=>{event.preventDefault();const tag=$('#tag-input').value.trim();if(!tag)return;if(item.tags.some(value=>value.toLocaleLowerCase()===tag.toLocaleLowerCase())){toast(t('这个标签已经存在'));return}busy($('#save-tag'),()=>saveTags([...item.tags,tag]))};
 document.querySelectorAll('#detail-content [data-remove-tag]').forEach(button=>button.onclick=()=>busy(button,()=>saveTags(item.tags.filter((_,index)=>index!==Number(button.dataset.removeTag)))));
 $('#edit-title').onclick=()=>{$('#rename-title').value=item.title;StellarDrafts.track($('#rename-title'),id+':title');$('#title-editor').hidden=false;$('#edit-title').hidden=true;$('#edit-content').disabled=true;$('#rename-title').focus();$('#rename-title').select()};
 $('#cancel-title').onclick=cancelTitle;
 $('#rename-title').onkeydown=event=>{if(event.key==='Escape'){event.preventDefault();event.stopPropagation();cancelTitle()}};
 const titleForm=$('#title-editor'),titleInput=$('#rename-title');let titleSaving=false;
 const saveDetailTitle=async()=>{
  if(titleSaving)return false;const title=titleInput.value.trim();if(!title){toast(t('标题不能为空'));return false}
  if(title===item.title){cancelTitle();return true}
  titleSaving=true;for(const control of titleForm.querySelectorAll('input,button'))control.disabled=true;
  try{await api('/api/items/'+id+'/title',{title,expected_title:StellarDrafts.base(titleInput)??item.title});StellarDrafts.saved(titleForm);if(titleForm.isConnected&&selectedId===id&&$('#detail-dialog').open)await detail(id);await refresh();toast(t('标题已保存'));return true}
  catch(error){StellarDrafts.status(titleForm,'保存失败：'+error.message,true);toast(error.message);return false}finally{titleSaving=false;for(const control of titleForm.querySelectorAll('input,button'))control.disabled=false}
 };
 titleForm.onsubmit=event=>{event.preventDefault();return saveDetailTitle()};StellarDrafts.register(titleForm,saveDetailTitle);
 if($('#open-pdf-default'))$('#open-pdf-default').onclick=()=>busy($('#open-pdf-default'),async()=>{await api('/api/items/'+id+'/open-file',{});toast(t('已交给系统默认 PDF 程序打开'))});
 if($('#full-pdf-summary'))$('#full-pdf-summary').onclick=()=>busy($('#full-pdf-summary'),async()=>{await api('/api/items/'+id,{full_pdf:true});toast(t('已加入全文整理队列，长文件可能需要较长时间'));await refresh()});
 if($('#reparse-file'))$('#reparse-file').onclick=()=>busy($('#reparse-file'),async()=>{const data=await api('/api/items/'+id+'/reextract',{});await detail(id);await refresh();toast(data.parsed?t('原文件已重新解析，将按当前设置生成摘要'):t('未取得正文，请查看详情中的原因'))});
 if(!$('#detail-dialog').open)$('#detail-dialog').showModal();

 $('#retry-ai').onclick=()=>busy($('#retry-ai'),async()=>{await api('/api/items/'+id,{});toast(item.text||item.user_context||item.scan_summary_available?t('已加入整理队列'):t('请先补充正文'));await refresh()});
 $('#edit-content').disabled=isReading(item);
 $('#edit-content').onclick=()=>{
  const reading=detailReadingPosition,scroll=$('#detail-dialog').scrollTop;
  const restorePosition=()=>{
   if(reading&&reading===detailReadingPosition&&selectedId===id){
    $('#detail-dialog').scrollTop=scroll;
    $('#detail-reader-edit').focus({preventScroll:true});
   }
  };
  $('#edit-title').disabled=true;const editor=document.createElement('section');editor.id='body-editor';editor.dataset.draftForm='true';
  editor.innerHTML=t('<label>标题<input id="detail-title"></label><label>正文<textarea class="edit-text" id="detail-edit"></textarea></label><button class="primary" id="save-content">保存并重新整理</button><button class="secondary" id="save-body-only">保存正文</button><button class="secondary" id="cancel-body">取消</button>');$('#detail-content').append(editor);
  const title=editor.querySelector('#detail-title'),text=editor.querySelector('#detail-edit');title.value=item.title;text.value=item.text;StellarDrafts.track(title,id+':body-title');StellarDrafts.track(text,id+':body');text.focus();$('#edit-content').disabled=true;let saving=null;
  const saveBody=()=>saving??=(async()=>{StellarDrafts.status(editor,'正在保存…');for(const control of editor.querySelectorAll('input,textarea,button'))control.disabled=true;try{await api('/api/items/'+id,{title:title.value,text:text.value,expected_text:StellarDrafts.base(text),expected_title:StellarDrafts.base(title),defer_summary:true});StellarDrafts.saved(editor);return true}catch(error){StellarDrafts.status(editor,'保存失败：'+error.message,true);toast(error.message);return false}finally{for(const control of editor.querySelectorAll('input,textarea,button'))control.disabled=false;saving=null}})();
  StellarDrafts.register(editor,saveBody);
  editor.querySelector('#save-body-only').onclick=async()=>{
   if(await saveBody()&&detailReadingPosition&&selectedId===id&&editor.isConnected){
    await detail(id);restorePosition();await refresh();
   }
  };
  editor.querySelector('#save-content').onclick=()=>busy($('#save-content'),async()=>{if(await saveBody()){await api('/api/items/'+id,{});await detail(id);restorePosition();await refresh();toast(t('正文已保存并重新索引'))}});
  const cancel=()=>{if(saving)return;StellarDrafts.cancel(editor);editor.remove();$('#edit-title').disabled=false;$('#edit-content').disabled=false;restorePosition()};editor.querySelector('#cancel-body').onclick=cancel;
  editor.addEventListener('keydown',event=>{if(event.key==='Escape'){event.preventDefault();event.stopPropagation();cancel()}});
 };

 restoreReading?.();
 if(restoreLinkFocus)$('#edit-link').focus({preventScroll:true});
}
async function applyUILanguage(language){
 const changed=StellarI18n.language!==language;StellarI18n.setLanguage(language);$('#ui-language').value=language;$('#tutorial-open').href='/tutorial?lang='+language;
 for(const id of ['tutorial-update-open','tutorial-whats-new']){const link=$('#'+id);if(link)link.href='/tutorial?lang='+language+'#whats-new'}
 if(changed&&!$('#settings-save').disabled)$('#settings-save').textContent=t('保存设置');
 updateInputMode();if($('#settings-dialog').open)void globalThis.StellarSemantic?.refresh();
 $('#interface-toggle').textContent=(globalThis.__stellarDesktop===true||(globalThis.location?.search||'').includes('desktop=1'))?t('切到网页模式'):t('切到桌面模式');
 if(changed)librarySearchHistory?.refresh();
 if(changed){renderAttachments();if(sending)$('#composer-status').textContent=t('正在处理…');if(latestStatus){$('#backend-status').textContent=latestStatus.settings.backend==='api'?t(latestStatus.model_api?.configured?'API 配置已保存，可测试连接':'请先配置模型 API'):Object.entries(latestStatus.backends).map(([key,value])=>key+': '+t(value?'已找到 CLI（登录状态需调用验证）':'未找到')).join(' · ');$('#data-dir').textContent=latestStatus.data_dir}if(lastUpdateState)renderUpdate(lastUpdateState);renderModelReadiness(latestStatus);globalThis.StellarLibraryPreview?.refresh();if($('#tasks-dialog').open)void globalThis.StellarTasks?.refresh();renderSidebar();renderChat(false);updateModelLabel();if($('#library-dialog').open)await renderLibrary();if($('#detail-dialog').open&&!$('#detail-edit')&&(!$('#title-editor')||$('#title-editor').hidden)&&(!$('#tag-editor')||$('#tag-editor').hidden)&&!StellarNotes.isDirty(selectedId)&&!globalThis.StellarAttachmentOrder?.isBusy(selectedId))await detail(selectedId);}
}
let fontSizeRevision=0,fontSizeChanging=false,fontSaveQueue=Promise.resolve();
function applyUIFontSize(size){
 const value=Number(size);if(!Number.isInteger(value)||value<12||value>24)return;
 document.documentElement?.style?.setProperty('--ui-font-size',value+'px');
 $('#ui-font-size').value=String(value);$('#ui-font-size-value').textContent=value+' px';
 try{localStorage.setItem('stellar.ui-font-size',String(value))}catch{}
}
async function saveUIFontSize(){
 const size=Number($('#ui-font-size').value),revision=++fontSizeRevision,previous=latestStatus?.settings?.ui_font_size||14;
 fontSizeChanging=true;applyUIFontSize(size);
 try{const request=fontSaveQueue.catch(()=>{}).then(()=>api('/api/appearance',{ui_font_size:size}));fontSaveQueue=request;await request;if(latestStatus)latestStatus.settings.ui_font_size=size;if(revision===fontSizeRevision){fontSizeChanging=false;toast(t('字号已保存'))}}
 catch(error){if(revision===fontSizeRevision){fontSizeChanging=false;applyUIFontSize(latestStatus?.settings?.ui_font_size||previous);toast(error.message)}}
}
$('#ui-font-size').oninput=()=>{fontSizeChanging=true;applyUIFontSize($('#ui-font-size').value)};
$('#ui-font-size').onchange=saveUIFontSize;
$('#ui-font-size-reset').onclick=()=>{applyUIFontSize(14);return saveUIFontSize()};
try{applyUIFontSize(Number(localStorage.getItem('stellar.ui-font-size'))||14)}catch{}
let contentFontScale=100,savedContentFontScale=100,contentFontRevision=0,contentFontChanging=false,contentFontTimer,contentFontQueue=Promise.resolve();
function applyContentFontScale(scale){
 const value=Number(scale);if(!Number.isInteger(value)||value<70||value>200)return;
 contentFontScale=value;document.documentElement?.style?.setProperty('--content-font-scale',String(value/100));
 $('#content-font-scale-value').textContent=value+'%';
 try{localStorage.setItem('stellar.content-font-scale',String(value))}catch{}
}
function syncContentFontScale(settings,revision){
 if(contentFontChanging||revision!==contentFontRevision)return;
 savedContentFontScale=settings.content_font_scale||100;applyContentFontScale(savedContentFontScale);
}
function changeContentFontScale(value){
 const scale=Math.min(200,Math.max(70,value));
 if(scale===contentFontScale)return;
 const revision=++contentFontRevision;contentFontChanging=true;applyContentFontScale(scale);
 toast(t('正文大小：')+scale+'%');clearTimeout(contentFontTimer);
 contentFontTimer=setTimeout(async()=>{
  try{const request=contentFontQueue.catch(()=>{}).then(()=>api('/api/appearance',{content_font_scale:scale}));contentFontQueue=request;await request;savedContentFontScale=scale;if(revision===contentFontRevision)contentFontChanging=false}
  catch(error){if(revision===contentFontRevision){contentFontChanging=false;applyContentFontScale(savedContentFontScale);toast(error.message)}}
 },180);
}
$('#content-font-reset').onclick=()=>changeContentFontScale(100);
document.addEventListener('keydown',event=>{
 if(event.defaultPrevented||event.isComposing||event.altKey||!(event.metaKey||event.ctrlKey))return;
 const plus=['+','='].includes(event.key)||event.code==='NumpadAdd';
 const minus=event.key==='-'||event.code==='Minus'||event.code==='NumpadSubtract';
 const reset=event.key==='0'||event.code==='Numpad0';
 if(!plus&&!minus&&!reset)return;
 event.preventDefault();changeContentFontScale(reset?100:contentFontScale+(plus?10:-10));
},true);
try{applyContentFontScale(Number(localStorage.getItem('stellar.content-font-scale'))||100)}catch{}
$('#ui-language').onchange=async()=>{const select=$('#ui-language'),previous=StellarI18n.language,language=select.value;uiLanguageRevision++;languageChanging=true;select.disabled=true;try{await api('/api/language',{language});await applyUILanguage(language);toast(t('语言已切换'))}catch(error){select.value=previous;toast(error.message)}finally{languageChanging=false;select.disabled=false}};
$('#settings-open').onclick=()=>{$('#settings-dialog').showModal();loadStatus().catch(e=>toast(e.message))};
globalThis.StellarOpenPanel=async panel=>{if(panel==='tasks'){await refresh();$('#tasks-open').click();return true}if(!['settings','updates'].includes(panel))return false;try{if(!$('#settings-dialog').open)$('#settings-dialog').showModal();await loadStatus();if(panel==='updates'){$('#version-updates').scrollIntoView({block:'center'});renderUpdate(await api('/api/update/check',{}))}return true}catch(error){toast(error.message);return false}};
function renderModelReadiness(data){
 const target=$('#model-readiness');if(!target||!data)return;
 const backend=$('#backend').value||data.settings.backend,apiMode=backend==='api';
 const found=apiMode?data.model_api?.configured:data.backends?.[backend];
 target.querySelector('[data-readiness-status]').textContent=t(found?(apiMode?'已保存 API 配置；连接状态需测试。':'已找到所选 CLI；登录和网络状态需测试。'):(apiMode?'尚未配置模型 API。':'尚未找到所选 CLI。'));
 target.querySelector('[data-readiness-next]').textContent=t(found?'点击下方「测试模型连接」，用简短请求检查当前配置。':'可安装并登录所选 CLI 后重启应用，或选择自定义模型 API。桌面聊天软件的登录不等于 CLI 已登录。');
}
async function loadStatus(){const companyRevision=globalThis.StellarCompanyAI?.revision();const proxyRevision=globalThis.StellarModelProxy?.revision();const currentBackendRevision=backendRevision;const contentRevision=contentFontChanging?-1:contentFontRevision,fontRevision=fontSizeChanging?-1:fontSizeRevision,revision=uiLanguageRevision;const data=await api('/api/status');token=data.token;latestStatus=data;globalThis.StellarStorage?.syncLibrary(data.data_dir,data.storage_revision);syncMemoryAccess(data);syncTutorialUpdate(data.tutorial_update);globalThis.StellarBackups?.sync(data.backup);consumeCompletionEvents(data);globalThis.StellarCompanyAI?.sync(data.company_model,companyRevision);syncContentFontScale(data.settings,contentRevision);if(!fontSizeChanging&&fontRevision===fontSizeRevision)applyUIFontSize(data.settings.ui_font_size||14);if(!languageChanging&&revision===uiLanguageRevision)await applyUILanguage(data.settings.ui_language||'zh');globalThis.StellarBackups?.syncLocation(data.library_location);$('#interface-toggle').hidden=!data.desktop?.supports_window;$('#interface-settings').hidden=$('#interface-toggle').hidden;$('#interface-toggle').textContent=(globalThis.__stellarDesktop===true||(globalThis.location?.search||'').includes('desktop=1'))?t('切到网页模式'):t('切到桌面模式');if(data.update)renderUpdate(data.update);supportsWebCapture=data.capabilities?.generic_page_capture===true;supportsCapture=data.capabilities?.conversation_capture===true&&data.capabilities?.manual_browser_login===true&&data.capabilities?.in_place_browser_read===true;$('#service-alert').hidden=supportsCapture;if(currentBackendRevision===backendRevision)$('#backend').value=data.settings.backend;globalThis.StellarModelAPI?.sync(data.model_api);globalThis.StellarModelProxy?.sync(data.settings.model_proxy,data.settings.capture_proxy,proxyRevision);$('#auto-ai').checked=data.settings.auto_ai;if($('#summary-language'))$('#summary-language').value=data.settings.summary_language||'auto';$('#completion-notifications').checked=data.settings.completion_notifications===true;$('#capture-background').checked=data.settings.capture_background!==false;$('#capture-scope').value=data.settings.capture_scope||'recent';$('#capture-close-tabs').checked=data.settings.capture_close_tabs!==false;$('#backend-status').textContent=data.settings.backend==='api'?t(data.model_api?.configured?'API 配置已保存，可测试连接':'请先配置模型 API'):Object.entries(data.backends).map(([k,v])=>k+': '+(v?t('已找到 CLI（登录状态需调用验证）'):t('未找到'))).join('　');$('#data-dir').value=$('#data-dir').title=data.data_dir;updateModelLabel();renderModelReadiness(data)}
$('#close-capture-browsers').onclick=()=>busy($('#close-capture-browsers'),async()=>{await api('/api/browser/close',{});toast(t('专用浏览器已关闭，登录资料已保留'))});
$('#settings-save').onclick=()=>busy($('#settings-save'),async()=>{await api('/api/settings',{backend:$('#backend').value,auto_ai:$('#auto-ai').checked,summary_language:$('#summary-language')?.value || 'auto',completion_notifications:$('#completion-notifications').checked,capture_background:$('#capture-background').checked,capture_close_tabs:$('#capture-close-tabs').checked,capture_scope:$('#capture-scope').value});$('#settings-dialog').close();toast(t('设置已保存；等待中的资料可手动重新整理'))});
$('#model-open').onclick=()=>{$('#settings-dialog').showModal();loadStatus().catch(e=>toast(e.message))};
function updateModelLabel(){$('#gemini-cli-help').hidden=$('#backend').value!=='gemini';$('#model-label').textContent=$('#backend').value==='api'?t('模型 API')+' · '+($('#api-model').value||'API'):$('#backend').value==='gemini'?'Gemini':$('#backend').value==='claude'?'Claude':'ChatGPT · Codex'}
globalThis.StellarCompanyAI?.setup({api,toast,reload:loadStatus,onModeChanged:refreshCaptureUI});
globalThis.StellarSemantic?.bind({api,toast});globalThis.StellarModelAPI?.bind({api,toast});globalThis.StellarModelProxy?.bind({api,toast});
$('#backend').addEventListener('change',()=>{backendRevision++;updateModelLabel()});
$('#settings-save').onclick=()=>busy($('#settings-save'),async()=>{if($('#completion-notifications').checked&&globalThis.Notification&&Notification.permission==='default')await Notification.requestPermission();const body={model_proxy:globalThis.StellarModelProxy?.collect(),capture_proxy:globalThis.StellarModelProxy?.collectBrowser(),backend:$('#backend').value,auto_ai:$('#auto-ai').checked,summary_language:$('#summary-language')?.value || 'auto',completion_notifications:$('#completion-notifications').checked,capture_background:$('#capture-background').checked,capture_close_tabs:$('#capture-close-tabs').checked,capture_scope:$('#capture-scope').value};if(body.backend==='api')body.model_api=StellarModelAPI.collect();const saved=await api('/api/settings',body);await globalThis.StellarSemantic?.save();if(body.backend==='api')StellarModelAPI.saved(saved.model_api);globalThis.StellarModelProxy?.saved(saved.model_proxy,saved.capture_proxy);updateModelLabel();await loadStatus();$('#settings-dialog').close();toast(t('设置已保存'))});
let tutorialUpdateEdition=null, acknowledgedTutorialEdition=null;
function syncTutorialUpdate(edition){
 const notice=$('#tutorial-update-notice');
 tutorialUpdateEdition=edition||null;
 if(notice)notice.hidden=!edition||edition===acknowledgedTutorialEdition;
}
async function acknowledgeTutorialUpdate(){
 const edition=tutorialUpdateEdition;
 if(!edition||edition===acknowledgedTutorialEdition)return;
 try{
  const state=await api('/api/tutorial/acknowledge',{edition});
  if(state.edition!==edition)acknowledgedTutorialEdition=edition;
  syncTutorialUpdate(state.edition);
 }catch(error){toast(error.message)}
}
for(const id of ['tutorial-update-open','tutorial-update-dismiss','tutorial-whats-new']){
 $('#'+id)?.addEventListener('click',()=>void acknowledgeTutorialUpdate());
}
async function openFirstRunTutorial(){
 // The macOS host creates its WebKit window on demand. WebKit can still report
 // that page hidden during startup, even though the host opened the window.
 const backgroundTab=document.hidden&&globalThis.__stellarDesktop!==true;
 if(!latestStatus?.tutorial_pending||backgroundTab||document.querySelector('dialog[open]'))return;
 const state=await api('/api/tutorial/claim',{});
 latestStatus.tutorial_pending=false;
 if(!state.show)return;
 $('#first-run-tutorial-frame').src='/tutorial?embedded=1&lang='+StellarI18n.language;
 $('#first-run-tutorial').showModal();
}
$('#first-run-tutorial').addEventListener('close',()=>$('#first-run-tutorial-frame').removeAttribute('src'));
window.addEventListener('message',event=>{
 if(event.origin!==location.origin||event.source!==$('#first-run-tutorial-frame').contentWindow||event.data!=='stellar-tutorial-close')return;
 $('#first-run-tutorial').close();
});
document.addEventListener('visibilitychange',()=>void openFirstRunTutorial().catch(()=>{}));
(async()=>{for(const c of conversations)for(const m of c.messages||[]){if(m.text==='这份资料已经在知识库里了，可以直接打开查看。'&&m.items?.length===1){m.archiveOnly=true;m.reusedItemIds=m.items;}if(m.pending&&!m.requestId){m.pending=false;m.error=true;m.text=t('上次请求因页面关闭而中断。归档资料可在知识库中查看；提问请重新发送。')}}renderSidebar();renderChat();updateSend();try{await loadStatus();try{await loadSharedChats();resumeQuestionJobs()}catch(e){toast(t('对话同步未完成，已保留浏览器记录：')+e.message)}updateModelLabel();await refresh();await globalThis.StellarOpenPanel(new URLSearchParams(globalThis.location?.search||'').get('panel'));await openFirstRunTutorial();await openLinkedMemory();scheduleArchivePoll(activeWork?1000:10000)}catch(e){toast(t('无法连接本地服务：')+e.message)}})();

let updateTimer;
function renderUpdate(s){
 lastUpdateState=s;
 const recovery=s.recovery,repair=recovery?.kind==='copy';
 $('#update-recovery').hidden=!recovery;
 $('#update-recovery-summary').textContent=recovery?t(repair?'新版安装失败，已从恢复副本启动旧版，资料完好。':'新版安装失败，已恢复原安装并启动旧版，资料完好。'):'';
 $('#update-repair').hidden=!repair;
 const location=$('#update-repair-location');
 location.hidden=!recovery?.original_install_dir;
 location.textContent=recovery?.original_install_dir?t('原安装目录')+' · '+recovery.original_install_dir:'';
 $('#update-open-log').hidden=!recovery?.has_log;
 const labels={checking:t('正在检查更新…'),downloading:t('正在下载 ')+s.progress+'%',verifying:t('正在校验安装包…'),installing:t('正在升级，程序即将重启，请稍后刷新页面。'),manual:t('安装包已打开，请完成安装。')};
 let detail=t(s.error)||labels[s.phase];
 if(!detail){
  if(s.available)detail=t('发现新版本 ')+s.latest;
  else if(!s.supported)detail=t('源码运行；安装版支持一键升级');
  else if(s.checked_at)detail=s.current===s.latest?t('已是最新版本'):t('检查完成，当前没有可安装的新版本');
 }
 $('#update-status').textContent=[t('当前版本 ')+s.current,detail].filter(Boolean).join(' · ');
 const active=['checking','downloading','verifying','installing'].includes(s.phase);
 $('#update-check').disabled=active;
 $('#update-install').hidden=repair||!s.supported||!s.available;
 $('#update-install').disabled=active;
 $('#update-download').hidden=repair||!(s.available&&!s.supported||s.phase==='manual');
 if(s.available&&!s.supported&&!active)$('#update-status').textContent+=' · '+t('此版本不支持自动安装，请下载安装包升级；本机资料会保留。');
}
async function checkForUpdates(){renderUpdate({...lastUpdateState,phase:'checking',error:null});try{const result=await api('/api/update/check',{});renderUpdate(result);if(!result.error)toast(t(result.available?'已检查，发现新版本':'检查完成，当前没有可安装的新版本'));return result}catch(error){renderUpdate({...lastUpdateState,phase:'error',error:error.message});throw error}}
$('#update-check').onclick=()=>busy($('#update-check'),checkForUpdates,t('正在检查更新…'));
$('#update-open-log').onclick=()=>busy($('#update-open-log'),()=>api('/api/update/open-log',{}));
$('#update-install').onclick=()=>busy($('#update-install'),async()=>{
 renderUpdate(await api('/api/update/install',{}));
 clearInterval(updateTimer);
 updateTimer=setInterval(async()=>{try{const s=await api('/api/update');renderUpdate(s);if(['error','manual','idle'].includes(s.phase))clearInterval(updateTimer)}catch(e){clearInterval(updateTimer);$('#update-status').textContent=t('服务正在重启，请稍后刷新页面。')}},1000);
});

let importingBackup=false;
$('#import-backup').onclick=$('#library-import').onclick=()=>{if(!importingBackup)$('#backup-input').click()};
$('#backup-input').onchange=async()=>{
 const file=$('#backup-input').files[0];if(!file)return;
 importingBackup=true;$('#import-backup').disabled=$('#library-import').disabled=true;
 $('#import-status').textContent=t('正在导入备份，请稍候…');toast(t('正在导入知识库备份…'));
 try{
  if(file.size>8*1024**3)throw Error(t('备份不能超过 8 GB'));
  const send=()=>fetch('/api/import',{method:'POST',headers:{'Content-Type':'application/zip','X-Knowledge-Token':token},body:file,signal:AbortSignal.timeout(300000)});
  let response=await send();
  if(response.status===403){token=(await api('/api/status')).token;response=await send()}
  const result=await response.json();if(!response.ok)throw Error(result.error||t('导入失败'));
  const message=t('导入完成：新增 ')+result.imported+t(' 条，重复跳过 ')+result.skipped+t(' 条。');
  $('#import-status').textContent=message;await refresh();toast(message);
 }catch(e){$('#import-status').textContent=t('导入失败：')+e.message;toast(t('导入失败：')+e.message)}
 finally{importingBackup=false;$('#import-backup').disabled=$('#library-import').disabled=false;$('#backup-input').value=''}
};

let archivePollTimer;
const seenCompletionEvents=new Set();
function consumeCompletionEvents(status){
 for(const event of status.completion_events||[]){
  if(seenCompletionEvents.has(event.id))continue;seenCompletionEvents.add(event.id);
  if(!status.settings?.completion_notifications||status.desktop?.enabled||!globalThis.Notification||Notification.permission!=='granted')continue;
  const notification=new Notification(t(event.stage==='done'?'资料已整理':'资料整理失败'),{body:t(event.stage==='done'?'可在知识库中查看。':'打开任务中心查看原因并重试。'),tag:event.id});
  notification.onclick=()=>{window.focus();void StellarOpenPanel('tasks');notification.close()};
 }
 if(seenCompletionEvents.size>300){seenCompletionEvents.clear();for(const event of status.completion_events||[])seenCompletionEvents.add(event.id)}
}
function scheduleArchivePoll(delay){clearTimeout(archivePollTimer);archivePollTimer=setTimeout(pollArchiveUpdates,delay)}
async function pollArchiveUpdates(){try{if(!document.hidden)await refresh();else if(latestStatus?.settings?.completion_notifications&&!latestStatus.desktop?.enabled)consumeCompletionEvents(await api('/api/status'))}catch{}finally{scheduleArchivePoll(!document.hidden?(activeWork?1000:2000):10000)}}
function resumeArchiveUpdates(){if(!document.hidden&&token&&historyLoaded)scheduleArchivePoll(0)}
document.addEventListener('visibilitychange',resumeArchiveUpdates);
window.addEventListener('focus',resumeArchiveUpdates);
window.addEventListener('pageshow',resumeArchiveUpdates);

globalThis.StellarBundles?.bind({api,toast,nativeVideo:()=>latestStatus?.desktop?.video_player===true,onSaved:async id=>{await refresh();if(selectedId===id&&$('#detail-dialog').open)await detail(id)}});

globalThis.StellarTasks?.bind({api,toast,openItem:id=>detail(id,true)});

globalThis.StellarLibraryPreview?.bind({api,toast,openDetails:id=>detail(id),openOriginal:openLibraryOriginal,link:originalLink,describe:libraryPresentation,onSaved:refresh});

async function localBackupList(){
 const dialog=$('#backup-history-dialog'),target=$('#backup-entries'),status=$('#backup-history-status');
 const result=await api('/api/backups');
 globalThis.StellarBackups?.sync(result.status);
 if(!dialog.open)return;
 const format=value=>new Date(value).toLocaleString(StellarI18n.locale,{dateStyle:'medium',timeStyle:'short'});
 const issueNames={missing_zip:'找不到备份 ZIP',missing_index:'缺少索引，验证后可重建',invalid_index:'索引损坏，验证后可重建',unreadable_index:'备份索引不可读取'};
 const reasonNames={recovered:'原类型未知的备份',daily:'每日备份',upgrade:'升级前备份',manual:'手动备份','before-restore':'恢复前备份'};
 const verificationNames={verified:'数据库与原件已验证',failed:'备份验证失败',inconsistent:'恢复前现场副本未通过验证'};
 const verifyFocus=document.activeElement?.dataset;
 const rows=result.items.map(entry=>{
  const row=document.createElement('li'),details=document.createElement('div'),title=document.createElement('strong'),
        metadata=document.createElement('small'),actions=document.createElement('div'),
        restore=document.createElement('button'),verify=document.createElement('button');
  const verification=entry.verification,verificationState=verification?.state;
  const canRestore=!entry.index_issue&&!['failed','inconsistent'].includes(verificationState);
  row.className='backup-history-row';
  row.title=entry.folder||'';
  title.textContent=format(entry.created)+' · '+t(reasonNames[entry.reason]||entry.reason);
  const verificationLabel=verificationState==='verified'&&verification.mode==='legacy'
    ?'完整性已验证（旧版无逐文件清单）':verificationNames[verificationState]||'尚未验证';
  metadata.textContent=[entry.shared?t('去重快照（需保留共享附件目录）'):'',(entry.size/1048576).toFixed(1)+' MiB',t(issueNames[entry.index_issue]||verificationLabel),
    verification?.chat_history_checked?t('对话记录已验证'):'',
    verification?.error?t(verification.error):verification?.anomalies?.map(t).join(' · '),
    !entry.library_id?t('来源知识库未知'):entry.library_id!==result.status?.library_id?t('其他知识库'):'',
    entry.folder&&entry.folder!==result.status?.folder?t('旧备份目录'):''].filter(Boolean).join(' · ');
  if(verification?.checked_at)metadata.title=t('最近验证：')+format(verification.checked_at);
  details.append(title,metadata);
  actions.className='backup-history-actions';
  for(const button of [restore,verify]){button.type='button';button.className='secondary'}
  restore.textContent=t('恢复此备份');
  restore.disabled=!canRestore;
  restore.onclick=async()=>{
   if(!confirm(t('恢复会将资料、速记和对话恢复到此备份的时间点。恢复前会自动保存当前资料。继续？')))return;
   restore.disabled=verify.disabled=true;
   try{
    if(!await StellarDrafts.flush())return;
    await api('/api/backups/restore',{id:entry.id,folder:entry.folder,confirmed:true});
    await StellarDrafts.clearAll();
    location.reload();
   }catch(error){toast(error.message)}
   finally{restore.disabled=!canRestore;verify.disabled=false}
  };
  verify.dataset.backupVerify=entry.id;
  verify.dataset.backupFolder=entry.folder;
  verify.textContent=t('验证此备份');
  verify.onclick=async()=>{
   restore.disabled=verify.disabled=true;
   try{
    await api('/api/backups/verify',{id:entry.id,folder:entry.folder});
    toast(t('备份验证通过，当前资料未修改'));
   }catch(error){toast(error.message)}
   finally{
    restore.disabled=!canRestore;verify.disabled=false;
    try{await localBackupList()}catch(error){toast(error.message)}
   }
  };
  actions.append(restore,verify);
  row.append(details,actions);
  return row;
 });
 target.replaceChildren(...rows);
 status.textContent=rows.length?StellarI18n.count(rows.length,'份备份','backup','backups'):t('暂无本机备份。');
 if(verifyFocus?.backupVerify)Array.from(target.querySelectorAll('[data-backup-verify]')).find(
  button=>button.dataset.backupVerify===verifyFocus.backupVerify&&button.dataset.backupFolder===verifyFocus.backupFolder
 )?.focus({preventScroll:true});
}
$('#backup-list').onclick=async()=>{
 const dialog=$('#backup-history-dialog'),status=$('#backup-history-status');
 $('#backup-entries').replaceChildren();
 status.textContent=t('正在读取备份记录…');
 dialog.showModal();
 try{await localBackupList()}catch(error){status.textContent=error.message}
};

if(globalThis.StellarUploads)StellarUploads.bind(api);

document.addEventListener('click',event=>{const button=event.target.closest('[data-origin-item]');if(!button?.dataset?.origin||!button.dataset.originItem)return;let origin;try{origin=JSON.parse(button.dataset.origin)}catch{return}event.preventDefault();if(!origin.page){detail(button.dataset.originItem,true).then(()=>locateCitedPassage(button)).catch(error=>toast(error.message));return}const path='/api/items/'+button.dataset.originItem+(origin.batch_id?'/additions/'+origin.batch_id:'')+(origin.attachment_id?'/attachments/'+origin.attachment_id:'');StellarPDF.open(path,origin.name,origin.page)});

if(globalThis.StellarBackups)StellarBackups.bind({api,toast,localBackupList,prepareRestart:async()=>{
 if(sending)throw new Error(t('请等待当前任务、备份或升级完成后再重启。'));
 await sharedChatSaves;
 return StellarDrafts.flush();
}});

globalThis.StellarStorage?.bind({api,bindBackdropDismiss});

// Native desktop downloads report into the dialog that initiated them.
const desktopDownloadContexts=new Map();
document.addEventListener('click',event=>{const anchor=event.target.closest('a[href]');if(!anchor?.href)return;desktopDownloadContexts.set(anchor.href,anchor.closest('dialog')||document.querySelector('main'));if(desktopDownloadContexts.size>32)desktopDownloadContexts.delete(desktopDownloadContexts.keys().next().value)},true);
document.addEventListener('stellar-download',event=>{
 const value=event.detail;if(!value?.url)return;const context=desktopDownloadContexts.get(value.url),dialogs=[...document.querySelectorAll('dialog[open]')];
 const parent=context?.isConnected&&context.tagName==='DIALOG'&&context.open?context:dialogs[dialogs.length-1];
 const labels={preparing:'正在准备下载…',saving:'正在保存附件…',complete:'已保存：',cancelled:'已取消下载',error:'下载未完成：'};
 const message=t(labels[value.state]||'正在保存附件…')+(value.state==='complete'?value.path:value.state==='error'?value.message:value.bytes?' '+(value.bytes/1048576).toFixed(1)+' MB'+(value.total?' / '+(value.total/1048576).toFixed(1)+' MB':''):'');
 if(!parent){toast(message);return}
 let line=parent.querySelector('[data-desktop-download-status]');if(!line){line=document.createElement('p');line.dataset.desktopDownloadStatus='';line.setAttribute('role','status');line.className='muted';parent.append(line)}line.textContent=message;
});

globalThis.StellarAttachmentOrder?.bind({api,toast});

$('#backend').addEventListener('change',()=>renderModelReadiness(latestStatus));

// Wall-clock gaps include real sleep, browser suspension and heavily throttled
// tabs. Reconnect by reading server state; never resubmit a question on wake.
let lastSessionHeartbeat=Date.now();
globalThis.StellarSessionRecovery={gaps:0,lastGapSeconds:0,check(now=Date.now()){
 const gap=now-lastSessionHeartbeat;lastSessionHeartbeat=now;
 if(gap<15000)return false;
 this.gaps++;this.lastGapSeconds=Math.round(gap/1000);
 if(activeQuestion?.progress)activeQuestion.progress.offline=true;
 if(token&&historyLoaded){lastHistoryPoll=0;void refresh().catch(()=>{});resumeArchiveUpdates()}
 return true;
}};
setInterval(()=>StellarSessionRecovery.check(),3000);

globalThis.StellarFederation?.bind({api,toast,token:()=>token});
globalThis.StellarMobile?.bind({api,toast});


async function openLinkedMemory(){
 const query=new URLSearchParams(globalThis.location?.search||'');
 const item=query.get('item'),validId=value=>/^[a-f0-9]{32}$/.test(value||'');
 if(!validId(item))return;
 await detail(item,true);
 const batch=query.get('batch_id'),attachment=query.get('attachment_id'),page=Number(query.get('page'));
 if((batch&&!validId(batch))||(attachment&&!validId(attachment)))return;
 const card=$('#detail-attachments')?.querySelector('[data-attachment="'+(attachment||'original')+'"][data-batch="'+(batch||'')+'"]');
 if(Number.isSafeInteger(page)&&page>0){
  const path='/api/items/'+item+(batch?'/additions/'+batch:'')+(attachment?'/attachments/'+attachment:'');
  StellarPDF.open(path,card?.querySelector('strong')?.textContent||'PDF',page);
 }else if(card&&(attachment||query.has('source'))){
  card.tabIndex=-1;card.focus();card.scrollIntoView({block:'nearest'});
 }
}

function syncMemoryAccess(status){
 const toggle=$('#memory-access');
 if(!toggle)return;
 toggle.checked=!!status.memory_mcp;
 toggle.disabled=!!status.settings.company_mode&&!toggle.checked;
 $('#memory-test').disabled=$('#memory-test').dataset.testing==='true'||!toggle.checked||!!status.settings.company_mode;
}
const memoryClients={codex:'~/.codex/config.toml',claude:'.mcp.json',gemini:'~/.gemini/settings.json'};
async function showMemoryConfig(){
 const client=$('#memory-client').value;
 $('#memory-config').value='';
 $('#memory-copy').disabled=true;
 try{
  const {config}=await api('/api/memory/config',{client});
  if($('#memory-client').value!==client)return;
  $('#memory-config').value=config;
  $('#memory-copy').disabled=false;
  $('#memory-config-path').textContent=memoryClients[client];
 }catch(error){toast(error.message)}
}
$('#memory-setup').ontoggle=()=>{if($('#memory-setup').open)void showMemoryConfig()};
$('#memory-client').onchange=showMemoryConfig;
$('#memory-access').onchange=async event=>{
 const enabled=event.target.checked;
 try{await api('/api/memory/enable',{enabled})}catch(error){toast(error.message)}
 await loadStatus();
};
$('#memory-copy').onclick=async()=>{
 const field=$('#memory-config');
 if(!field.value)return;
 try{await navigator.clipboard.writeText(field.value);toast(t('配置已复制'))}
 catch{field.focus();field.select()}
};
$('#memory-test').onclick=async event=>{
 const button=event.currentTarget,line=$('#memory-result');
 button.dataset.testing='true';button.disabled=true;line.textContent=t('正在测试连接…');
 try{await api('/api/memory/test',{});line.textContent=t('已通过本机记忆接口读取测试')}
 catch(error){line.textContent=error.message}
 finally{delete button.dataset.testing;syncMemoryAccess(latestStatus)}
};
