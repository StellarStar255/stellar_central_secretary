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

 function layout(context,data,label,category,expanded){
  const groups=new Map();
  for(const topic of data.topics){
   const name=topic.override||topic.automatic;
   if(!groups.has(name))groups.set(name,[]);
   groups.get(name).push(topic);
  }
  const columns=[[]];
  let used=0;
  const available=height-160;
  for(const [name,topics] of groups){
   const color=palette[data.domains.indexOf(name)%palette.length];
   const count=topics.reduce((total,topic)=>total+topic.count,0);
   context.font=font(18,600);
   const title=wrap(context,label(name),columnWidth-84);
   const header={title,color,count,height:24+title.length*23};
   let needHeader=true;
   for(const topic of topics){
    const entries=[{name:category(topic.category),count:topic.count}];
    if(expanded.has(topic.category)){
     for(const item of topic.items)entries.push({name:item.title,detail:true});
    }
    for(const entry of entries){
     const size=entry.detail?13:15;
     context.font=font(size);
     const lines=wrap(context,entry.name,columnWidth-105);
     const row={...entry,lines,color,height:lines.length*20+10};
     if(used+row.height+(needHeader?header.height:0)>available){
      columns.push([]);
      used=0;
      needHeader=true;
     }
     if(needHeader){
      columns.at(-1).push(header);
      used+=header.height;
      needHeader=false;
     }
     columns.at(-1).push(row);
     used+=row.height;
    }
   }
  }
  return columns;
 }

 function paint(context,columns,index,total,data){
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
     row.title.forEach((line,i)=>context.fillText(line,x+18,y+23+i*23));
    }else{
     const indent=row.detail?63:37;
     context.fillStyle=row.color;
     context.fillRect(x+17,y-5,1,row.height+5);
     context.fillRect(x+17,y+15,indent-24,1);
     context.fillStyle=row.detail?'#536961':'#20372f';
     context.font=font(row.detail?13:15);
     row.lines.forEach((line,i)=>context.fillText(line,x+indent,y+15+i*20));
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
 }
 async function render(data,label,category,expanded){
  const canvas=document.createElement('canvas');
  canvas.width=2*width;
  canvas.height=2*height;
  const context=canvas.getContext('2d');
  context.scale(2,2);
  const columns=layout(context,data,label,category,expanded);
  const pages=[];
  for(let i=0;i<columns.length;i+=2){
   paint(context,columns.slice(i,i+2),i/2,Math.ceil(columns.length/2),data);
   pages.push(canvas.toDataURL('image/png').split(',')[1]);
   await new Promise(resolve=>setTimeout(resolve,0));
  }
  return pages;
 }
 return {render};
})();
