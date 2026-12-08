/* Translate only UI source strings. Never walk newly rendered user content. */
(()=>{
 const catalogues=globalThis.StellarTranslations||{};
 const escape=value=>value.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
 const pattern=new RegExp(Object.keys(catalogues.en||{}).sort((a,b)=>b.length-a.length).map(escape).join('|'),'g');
 let language='zh';try{language=new URLSearchParams(globalThis.location?.search||'').get('lang')||localStorage.getItem('stellar.ui-language')||'zh'}catch{}
 if(language!=='zh'&&!Object.hasOwn(catalogues,language))language='zh';
 const originalNodes=[],originalAttributes=[];const originalTitle=typeof document!=='undefined'?document.title:'';
 function t(value){const messages=catalogues[language];if(typeof value!=='string'||!messages)return value;return Object.hasOwn(messages,value)?messages[value]:value.replace(pattern,key=>messages[key]);}
 function message(value){const messages=catalogues[language];return messages&&Object.hasOwn(messages,value)?messages[value]:value;}
 function capture(){
  if(typeof document?.createTreeWalker!=='function')return;
  const walker=document.createTreeWalker(document.body,4);let node;
  while(node=walker.nextNode()){if(/[\u3400-\u9fff]/u.test(node.data)&&!node.parentElement?.closest('script,style,textarea,option[lang]'))originalNodes.push([node,node.data]);}
  for(const element of document.querySelectorAll('[placeholder],[title],[aria-label]'))for(const name of ['placeholder','title','aria-label']){const value=element.getAttribute(name);if(value&&/[\u3400-\u9fff]/u.test(value))originalAttributes.push([element,name,value]);}
 }
 function apply(){if(document.documentElement){document.documentElement.lang=language==='zh'?'zh-CN':language;document.documentElement.dir=language==='ar'?'rtl':'ltr';}if(originalTitle)document.title=t(originalTitle);for(const [node,value] of originalNodes)if(node.isConnected)node.data=t(value);for(const [element,name,value] of originalAttributes)if(element.isConnected)element.setAttribute(name,t(value));}
 function setLanguage(value,{persist=true}={}){if(value!=='zh'&&!Object.hasOwn(catalogues,value))throw Error('Unsupported display language');language=value;if(persist)try{localStorage.setItem('stellar.ui-language',value)}catch{}apply();}
 function ui(strings,...values){return strings.reduce((result,part,index)=>result+t(part)+(index<values.length?values[index]:''),'');}
 const countLabels={
  de:{item:['Eintrag','Einträge'],'active filter':['aktiver Filter','aktive Filter'],backup:['Sicherung','Sicherungen'],'sample item · every keyword must match':['Beispieleintrag · alle Suchbegriffe müssen übereinstimmen','Beispieleinträge · alle Suchbegriffe müssen übereinstimmen']},
  it:{item:['elemento','elementi'],'active filter':['filtro attivo','filtri attivi'],backup:['backup','backup'],'sample item · every keyword must match':['esempio · tutte le parole devono corrispondere','esempi · tutte le parole devono corrispondere']},
  pt:{item:['item','itens'],'active filter':['filtro ativo','filtros ativos'],backup:['backup','backups'],'sample item · every keyword must match':['exemplo · todas as palavras devem corresponder','exemplos · todas as palavras devem corresponder']},
  fr:{item:['élément','éléments'],'active filter':['filtre actif','filtres actifs'],backup:['sauvegarde','sauvegardes'],'sample item · every keyword must match':['exemple · tous les mots doivent correspondre','exemples · tous les mots doivent correspondre']},
  es:{item:['elemento','elementos'],'active filter':['filtro activo','filtros activos'],backup:['copia de seguridad','copias de seguridad'],'sample item · every keyword must match':['ejemplo · deben coincidir todas las palabras','ejemplos · deben coincidir todas las palabras']},
  ja:{item:['件'],'active filter':['件のフィルターを適用中'],backup:['件のバックアップ'],'sample item · every keyword must match':['件のサンプル資料 · すべてのキーワードに一致']},
  'zh-Hant':{item:['份資料'],'active filter':['項篩選'],backup:['份備份'],'sample item · every keyword must match':['份範例資料 · 所有關鍵字都必須符合']}
 };
 // A labeled total works for every grammatical number in Arabic and Russian.
 const totals={
   ar:{item:'عدد العناصر','active filter':'عوامل التصفية النشطة',backup:'النسخ الاحتياطية','sample item · every keyword must match':'مواد نموذجية تطابق جميع الكلمات'},
   ru:{item:'Материалов','active filter':'Активных фильтров',backup:'Резервных копий','sample item · every keyword must match':'Примеров со всеми ключевыми словами'}
  };
 function count(n,zh,one,many){
  if(totals[language]?.[one])return totals[language][one]+': '+n.toLocaleString(language);
  const labels=countLabels[language]?.[one];
  const noun=labels?(n===1?labels[0]:labels[1]??labels[0]):language==='zh'?zh:n===1?one:many;
  return n+' '+noun;
 }
 globalThis.StellarI18n={t,ui,message,count,setLanguage,apply,get language(){return language},get locale(){return language==='en'?'en-US':language==='zh'?'zh-CN':language}};
 capture();apply();
})();
