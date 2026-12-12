// Lay out the filtered tree independently of the current screen zoom and scroll.
globalThis.StellarMapExport=(()=>{
 const width=1200,height=840,margin=44,columnWidth=540;
 const palette=['#24785f','#4167a4','#96572c','#754b99','#176e84','#9e4257'];
 const font=(size,weight=400)=>weight+' '+size+'px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';

 function wrap(context,text,limit){
  const lines=[];
  let line='';
  for(const char of String(text).replace(/\s+/g,' ')){
   if(line&&context.measureText(line+char).width>limit){
    lines.push(line);
    line='';
   }
   line+=char;
  }
  lines.push(line);
  return lines;
 }

 async function layout(context,groups,signal){
  let batchStart=performance.now();
  const columns=[[]],available=height-160;
  let used=0;
  function nextColumn(){
   if(used)columns.push([]);
   used=0;
  }
  function add(row){
   columns.at(-1).push(row);
   used+=row.height;
  }
  for(const {name,count,topics,colorIndex} of groups){
   const color=palette[colorIndex%palette.length];
   context.font=font(18,600);
   const title=wrap(context,name,columnWidth-84);
   const header={title,name,color,count,height:24+title.length*23};
   // Repeated headings must leave room for at least one line of the item.
   const repeatHeader=title.length<=8?header:{...header,title:[title[0]+'…'],height:47};
   if(used+header.height+(topics.length?30:0)>available)nextColumn();
   for(let i=0;i<title.length;i+=28){
    if(i)nextColumn();
    const part=title.slice(i,i+28);
    add({...header,title:part,height:24+part.length*23});
   }
   for(const topic of topics){
    const entries=[{name:topic.name,count:topic.count}];
    for(const item of topic.items)entries.push({name:item.title,detail:true});
    let repeatTopic;
    for(const entry of entries){
     if(performance.now()-batchStart>32){
      await new Promise(resolve=>setTimeout(resolve,0));
      if(signal.aborted)return [];
      batchStart=performance.now();
     }
     context.font=font(entry.detail?13:15);
     const lines=wrap(context,entry.name,columnWidth-105);
     const row={...entry,lines,color,height:lines.length*20+10};
     if(!entry.detail)repeatTopic=lines.length<=8?row:{...row,lines:[lines[0]+'…'],height:30};
     const overhead=repeatHeader.height+(entry.detail?repeatTopic.height:0);
     // Keep normal rows together. Split oversized ones only at measured line breaks.
     let offset=0;
     while(offset<lines.length){
      if(available-used<30||(offset===0&&used+row.height>available&&overhead+row.height<=available)){
       nextColumn();
       add(repeatHeader);
       if(entry.detail)add(repeatTopic);
      }
      const capacity=Math.floor((available-used-10)/20);
      const part=lines.slice(offset,offset+capacity);
      add({...row,lines:part,height:part.length*20+10,count:offset?undefined:row.count});
      offset+=part.length;
     }
    }
   }
  }
  return columns;
 }
 function paint(context,columns,index,total,data){
  const lines=[];
  function draw(text,x,y,size,row,index){
   context.fillText(text,x,y);
   const level=index||row.detail?0:row.title?1:2;
   lines.push([text,x,y,size,context.measureText(text).width,level,level?row.name:'']);
  }
  context.fillStyle='#ffffff';
  context.fillRect(0,0,width,height);
  context.textBaseline='middle';
  context.textAlign='left';
  context.fillStyle='#173d34';
  context.font=font(26,650);
  context.fillText(StellarI18n.t('知识地图'),margin,47);
  context.font=font(15);
  context.textAlign='right';
  context.fillText(StellarI18n.count(data.total,'份资料','item','items'),width-margin,47);
  context.fillStyle='#ceded8';
  context.fillRect(margin,77,width-2*margin,1);
  context.fillRect(margin,height-50,width-2*margin,1);
  context.fillStyle='#566e66';
  context.fillText((index+1)+' / '+total,width-margin,height-26);
  context.textAlign='left';
  context.fillText('Stellar Secretary',margin,height-26);
  for(const [side,rows] of columns.entries()){
   const x=margin+side*(width-columnWidth-2*margin);
   let y=93;
   for(const row of rows){
    context.textAlign='left';
    if(row.title){
     context.fillStyle=row.color+'12';
     context.fillRect(x,y+5,columnWidth,row.height-10);
     context.fillStyle=row.color;
     context.fillRect(x,y+5,4,row.height-10);
     context.font=font(18,600);
     row.title.forEach((line,i)=>draw(line,x+18,y+23+i*23,18,row,i));
    }else{
     const indent=row.detail?63:37;
     context.fillStyle=row.color;
     context.fillRect(x+17,y-5,1,row.height+5);
     context.fillRect(x+17,y+15,indent-24,1);
     context.fillStyle=row.detail?'#536961':'#20372f';
     context.font=font(row.detail?13:15);
     row.lines.forEach((line,i)=>draw(line,x+indent,y+15+i*20,row.detail?13:15,row,i));
    }
    if(row.count!==undefined){
     context.textAlign='right';
     context.fillStyle=row.color;
     context.font=font(14,600);
     context.fillText(String(row.count),x+columnWidth-16,y+(row.title?23:15));
    }
    y+=row.height;
   }
  }
  return lines;
 }
 async function render(data,signal,send){
  const canvas=document.createElement('canvas');
  canvas.width=2*width;
  canvas.height=2*height;
  const context=canvas.getContext('2d');
  context.scale(2,2);
  const columns=await layout(context,data.groups,signal);
  const total=Math.ceil(columns.length/2);
  for(let page=0;page<total;page++){
   if(signal.aborted)return;
   const lines=paint(context,columns.slice(page*2,page*2+2),page,total,data);
   const image=canvas.toDataURL('image/png').split(',')[1];
   await send({page,total,image,lines});
  }
 }
 return {render};
})();
