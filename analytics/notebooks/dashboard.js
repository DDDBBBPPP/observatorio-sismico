'use strict';
const data=JSON.parse(document.getElementById('data').textContent),$=id=>document.getElementById(id);
const fmt=new Intl.NumberFormat('es-ES'),dec=new Intl.NumberFormat('es-ES',{minimumFractionDigits:1,maximumFractionDigits:1});
const magLabels=['M 4–<5','M 5–<6','M 6–<7','M ≥7'],depthLabels=['<70 km','70–<300 km','≥300 km','Sin dato'];
const colors=['#13aab8','#3d86c6','#255aa0','#758d9a'],NS='http://www.w3.org/2000/svg',maps=[];
let view={x:0,y:0,w:1000,h:500};
const zoned=(value,zone)=>{
  const parts=Object.fromEntries(new Intl.DateTimeFormat('en-GB',{timeZone:zone,day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).formatToParts(new Date(value)).map(part=>[part.type,part.value]));
  return `${parts.day}/${parts.month}/${parts.year} ${parts.hour}:${parts.minute}:${parts.second}`;
};
const utc=value=>`${zoned(value,'Europe/Madrid')} (España peninsular) · ${zoned(value,'UTC')} UTC`;
const magBin=value=>value<5?0:value<6?1:value<7?2:3;
const depthBin=value=>value==null?3:value<70?0:value<300?1:2;
const median=values=>{if(!values.length)return null;values.sort((a,b)=>a-b);let i=Math.floor(values.length/2);return values.length%2?values[i]:(values[i-1]+values[i])/2;};
function facts(period,mag,country){
  const start=period==='all'?Date.UTC(2024,0,1):Date.UTC(+period,0,1);
  const end=period==='all'||period==='2026'?Date.UTC(2026,11,1):Date.UTC(+period+1,0,1);
  return data.events.filter(e=>e[0]>=start&&e[0]<end&&(mag==='all'||(mag==='6plus'?e[1]>=6:magBin(e[1])===+mag-4))&&(country==='all'||(country==='NONE'?e[5]==null:e[5]===country)));
}
function bars(id,rows,limit=rows.length){
  rows=rows.slice(0,limit);const max=Math.max(0,...rows.map(row=>row[1]));
  $(id).replaceChildren(...rows.map(([label,count])=>{
    const row=document.createElement('div'),name=document.createElement('span'),track=document.createElement('div'),fill=document.createElement('div'),value=document.createElement('span');
    row.className='bar-row';name.className='bar-name';name.textContent=label;name.title=label;
    track.className='bar-track';track.setAttribute('role','img');track.setAttribute('aria-label',label+': '+fmt.format(count)+' registros; eje desde cero');
    fill.className='bar-fill';fill.style.width=max?count/max*100+'%':'0%';track.append(fill);
    value.className='bar-value';value.textContent=fmt.format(count);row.append(name,track,value);return row;
  }));
}
function monthsFor(period,events){
  const first=period==='all'?2024:+period,last=period==='all'?2026:+period,months=[],counts=[];
  for(let y=first;y<=last;y++)for(let m=1;m<=(y===2026?11:12);m++){months.push(y+'-'+String(m).padStart(2,'0'));counts.push(0);}
  const index=new Map(months.map((month,i)=>[month,i]));
  events.forEach(e=>counts[index.get(new Date(e[0]).toISOString().slice(0,7))]++);
  return {months,counts};
}
function line(months,counts){
  const width=matchMedia('(max-width:600px)').matches?360:800,left=42,right=12,plot=width-left-right;
  const svg=document.createElementNS(NS,'svg');svg.setAttribute('viewBox','0 0 '+width+' 210');svg.setAttribute('role','img');svg.setAttribute('aria-label','Evolución mensual; eje desde cero');
  const draw=(tag,attrs,text)=>{const node=document.createElementNS(NS,tag);Object.entries(attrs).forEach(([k,v])=>node.setAttribute(k,v));if(text!=null)node.textContent=text;svg.append(node);};
  const max=Math.max(1,...counts),x=i=>left+(months.length===1?plot/2:i*plot/(months.length-1)),y=v=>178-v/max*166;
  for(let i=0;i<=4;i++){const pos=y(max*i/4);draw('line',{x1:left,y1:pos,x2:width-right,y2:pos,stroke:'#b7cfd2'});draw('text',{x:left-7,y:pos+4,'text-anchor':'end',fill:'#45616a','font-size':11},fmt.format(Math.round(max*i/4)));}
  draw('polyline',{points:counts.map((v,i)=>x(i)+','+y(v)).join(' '),fill:'none',stroke:'#235462','stroke-width':3});
  counts.forEach((value,i)=>{const dot=document.createElementNS(NS,'circle'),title=document.createElementNS(NS,'title');dot.setAttribute('cx',x(i));dot.setAttribute('cy',y(value));dot.setAttribute('r',3);dot.setAttribute('fill','#235462');title.textContent=months[i]+': '+fmt.format(value)+' IDs';dot.append(title);svg.append(dot);});
  const step=Math.max(1,Math.ceil(months.length/(width<600?4:7)));
  months.forEach((v,i)=>{if(i%step===0||i===months.length-1)draw('text',{x:x(i),y:203,'text-anchor':'middle',fill:'#45616a','font-size':11},v.slice(2).replace('-','/'));});
  $('month-line').replaceChildren(svg);
}
function applyView(){view.w=Math.max(230,Math.min(1000,view.w));view.h=view.w/2;view.x=Math.max(0,Math.min(1000-view.w,view.x));view.y=Math.max(0,Math.min(500-view.h,view.y));maps.forEach(map=>map.svg.setAttribute('viewBox',view.x+' '+view.y+' '+view.w+' '+view.h));}
function zoom(factor){const x=view.x+view.w/2,y=view.y+view.h/2;view.w*=factor;view.x=x-view.w/2;view.y=y-view.w/4;applyView();}
function tip(map,event,p){const title=document.createElement('strong'),detail=document.createElement('span');title.textContent=p[6]||'Lugar sin dato';detail.textContent=utc(p[0])+' · M '+dec.format(p[1])+' · '+(p[2]==null?'profundidad sin dato':dec.format(p[2])+' km de profundidad');map.tip.replaceChildren(title,detail);map.tip.hidden=false;const box=map.host.getBoundingClientRect();map.tip.style.left=Math.max(7,Math.min(box.width-245,event.clientX-box.left+12))+'px';map.tip.style.top=Math.max(7,Math.min(box.height-72,event.clientY-box.top+12))+'px';}
function points(map,events){
  map.svg.querySelector('.points').replaceChildren(...events.map(p=>{
    const c=document.createElementNS(NS,'circle');c.setAttribute('class','point');c.setAttribute('cx',((p[3]+180)*1000/360).toFixed(2));c.setAttribute('cy',((90-p[4])*500/180).toFixed(2));c.setAttribute('r',Math.max(2.5,2.5+(p[1]-4)*2).toFixed(2));c.setAttribute('fill',colors[depthBin(p[2])]);
    c.setAttribute('aria-label',(p[6]||'Lugar sin dato')+' · '+utc(p[0]));
    c.addEventListener('pointerenter',e=>tip(map,e,p));c.addEventListener('pointermove',e=>{if(!map.tip.hidden)tip(map,e,p);});c.addEventListener('pointerleave',()=>map.tip.hidden=true);c.addEventListener('click',e=>tip(map,e,p));return c;
  }));
}
function makeMap(hostId,tipId){
  const host=$(hostId),map={host,tip:$(tipId),svg:$('world-template').content.firstElementChild.cloneNode(true)};host.append(map.svg);maps.push(map);let drag=null;
  map.svg.addEventListener('pointerdown',e=>{if(e.button!==0)return;drag={x:e.clientX,y:e.clientY,vx:view.x,vy:view.y};map.svg.setPointerCapture(e.pointerId);});
  map.svg.addEventListener('pointermove',e=>{if(!drag)return;const box=map.svg.getBoundingClientRect();view.x=drag.vx-(e.clientX-drag.x)*view.w/box.width;view.y=drag.vy-(e.clientY-drag.y)*view.h/box.height;applyView();});
  const end=()=>drag=null;map.svg.addEventListener('pointerup',end);map.svg.addEventListener('pointercancel',end);
  map.svg.addEventListener('wheel',e=>{e.preventDefault();zoom(e.deltaY<0?.8:1.25);},{passive:false});applyView();
}
function compare(period,mag,country,count,monthCount){
  if(period==='2025'||period==='2026'){
    const prev=period==='2025'?'2024':'2025',label=period==='2025'?'2024 completo':'enero–noviembre de 2025';
    let ref=facts(prev,mag,country);if(period==='2026')ref=ref.filter(e=>e[0]<Date.UTC(2025,11,1));
    if(!ref.length)return 'Sin porcentaje: '+label+' tiene 0 IDs con estos filtros.';
    const change=(count/ref.length-1)*100;return (change>0?'+':'')+dec.format(change)+' % frente a '+label+' ('+fmt.format(ref.length)+' IDs; misma duración y filtros).';
  }
  return (period==='2024'?'Primer año visible; sin periodo anterior. ':'Sin periodo anterior equivalente en el archivo. ')+'Media '+dec.format(count/monthCount)+' IDs/mes ('+monthCount+' meses).';
}
function render(){
  const started=performance.now(),period=$('year').value,mag=$('magnitude').value,country=$('country').value,selected=facts(period,mag,country),count=selected.length;
  const mags=[0,0,0,0],depths=[0,0,0,0],rank=new Map(),known=[];let strong=0,max=null,unassigned=0;
  for(const e of selected){mags[magBin(e[1])]++;depths[depthBin(e[2])]++;if(e[1]>=6)strong++;if(max==null||e[1]>max)max=e[1];if(e[2]!=null)known.push(e[2]);if(e[5]==null)unassigned++;const key=e[5]??'NONE';rank.set(key,(rank.get(key)||0)+1);}
  const monthly=monthsFor(period,selected),ranked=[...rank].map(([key,n])=>[key==='NONE'?'Sin país asignado':(data.countries[key]||key),n]).sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],'es'));
  $('period').textContent=period==='all'?'2024–nov 2026':period==='2026'?'ene–nov 2026':period+' completo';
  $('count').textContent=fmt.format(count);$('strong').textContent=fmt.format(strong);$('maximum').textContent=max==null?'Sin dato':'M '+dec.format(max);$('median').textContent=known.length?dec.format(median([...known]))+' km':'Sin dato';
  $('comparison').textContent=compare(period,mag,country,count,monthly.months.length);
  $('strong-context').textContent=count?dec.format(strong/count*100)+' % de '+fmt.format(count)+' IDs · umbral M ≥6':'Sin porcentaje: 0 IDs · umbral M ≥6';
  $('max-context').textContent=max==null?'Sin máximo: 0 IDs':'Referencia M 7: '+(max>=7?'alcanza':'no alcanza')+' el umbral; escala logarítmica.';
  $('median-context').textContent=fmt.format(known.length)+' de '+fmt.format(count)+' IDs con profundidad · referencia 70 km';
  $('unassigned').textContent=fmt.format(unassigned)+' sin país asignado; puede ser mar o tierra fuera de la cobertura cartográfica.';
  $('unknown-depth').textContent='Sin dato: '+fmt.format(depths[3])+' IDs. Todos los rangos suman '+fmt.format(count)+'.';
  $('rank-note').textContent=fmt.format(ranked.length)+' categorías · hasta 10 visibles · orden descendente · eje desde cero.';
  line(monthly.months,monthly.counts);bars('country-bars',ranked,10);bars('mag-bars',magLabels.map((v,i)=>[v,mags[i]]));bars('depth-bars',depthLabels.map((v,i)=>[v,depths[i]]));
  const sample=[...selected].sort((a,b)=>a[7]-b[7]).slice(0,360);
  $('sample').textContent='Mapa: '+fmt.format(sample.length)+' puntos de muestra de '+fmt.format(count)+' IDs filtrados.';$('large-sample').textContent=$('sample').textContent;
  $('year-summary').textContent='Muestra posterior al filtro; no representa densidad ni riesgo.';
  maps.forEach(map=>{map.tip.hidden=true;points(map,sample);});
  const peak=Math.max(...monthly.counts),peakMonth=monthly.months[monthly.counts.indexOf(peak)],periodName=period==='all'?'2024–noviembre 2026':period==='2026'?'enero–noviembre 2026':period+' completo';
  const findings=[
    periodName+': '+fmt.format(count)+' IDs filtrados, media '+dec.format(count/monthly.months.length)+' por mes en '+monthly.months.length+' meses; máximo mensual '+peakMonth+' ('+fmt.format(peak)+' IDs).',
    count?'M ≥6: '+fmt.format(strong)+' de '+fmt.format(count)+' IDs ('+dec.format(strong/count*100)+' %) en '+periodName+'.':'M ≥6: 0 de 0 IDs; porcentaje no calculable en '+periodName+'.',
    known.length?'Profundidad mediana '+dec.format(median([...known]))+' km entre '+fmt.format(known.length)+' de '+fmt.format(count)+' IDs; '+fmt.format(depths[3])+' sin dato y '+fmt.format(unassigned)+' sin país asignado.':'Profundidad: 0 de '+fmt.format(count)+' IDs con dato; mediana no calculable. '+fmt.format(unassigned)+' sin país asignado.'
  ];
  $('conclusions').replaceChildren(...findings.map(s=>{const li=document.createElement('li');li.textContent=s;return li;}));
  window.__atlasState={period,mag,country,count,strong,max,median:known.length?median([...known]):null,unassigned,magBins:mags,depthBins:depths,monthly,ranked,mapPoints:sample.length,renderMs:performance.now()-started};
}
$('queried').textContent=utc(data.queried_at);$('cutoff').textContent=utc(data.cutoff);$('generated').textContent=utc(data.generated_at);$('public-status').textContent=data.public_note;
for(const [code,name] of Object.entries(data.countries).sort((a,b)=>a[1].localeCompare(b[1],'es'))){const option=document.createElement('option');option.value=code;option.textContent=name;$('country').append(option);}
makeMap('normal-map','normal-tip');makeMap('large-map','large-tip');
const fromUrl=new URL(location.href).searchParams.get('year');$('year').value=['2024','2025','2026','all'].includes(fromUrl)?fromUrl:'2025';
for(const id of ['year','magnitude','country'])$(id).addEventListener('change',render);
document.querySelectorAll('[data-zoom]').forEach(button=>button.addEventListener('click',()=>zoom(button.dataset.zoom==='in'?.75:1/.75)));
const dialog=$('map-dialog'),expand=$('expand-map');expand.addEventListener('click',()=>{dialog.showModal();$('close-map').focus();});$('close-map').addEventListener('click',()=>dialog.close());dialog.addEventListener('close',()=>{maps.forEach(map=>map.tip.hidden=true);setTimeout(()=>expand.focus(),0);});
render();
