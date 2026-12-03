
'use strict';
const data=JSON.parse(document.getElementById('data').textContent);
const fmt=new Intl.NumberFormat('es-ES');
const one=new Intl.NumberFormat('es-ES',{minimumFractionDigits:1,maximumFractionDigits:1});
const $=id=>document.getElementById(id);
const depthColors=['#13aab8','#3d86c6','#255aa0'];
let year=2025,view={x:0,y:0,w:1000,h:500};
const maps=[];
const utcLabel=value=>new Date(value).toISOString().slice(0,16).replace('T',' ')+' UTC';
$('generated').textContent=` · Instantánea generada ${utcLabel(data.generated_at)}`;
function depthIndex(value) {return value==null?3:value<70?0:value<300?1:2;}
function chart(id,labels,values) {
  const maximum=Math.max(...values);
  $(id).replaceChildren(...labels.map((label,i)=>{
    const row=document.createElement('div');row.className='bar-row';
    const name=document.createElement('span');name.textContent=label;
    const track=document.createElement('div');track.className='bar-track';
    const fill=document.createElement('div');fill.className='bar-fill';fill.style.setProperty('--bar-width',`${values[i]/maximum*100}%`);track.append(fill);
    const count=document.createElement('span');count.className='bar-value';count.textContent=fmt.format(values[i]);
    row.append(name,track,count);return row;
  }));
}
function applyView() {
  view.w=Math.max(230,Math.min(1000,view.w));view.h=view.w/2;
  view.x=Math.max(0,Math.min(1000-view.w,view.x));view.y=Math.max(0,Math.min(500-view.h,view.y));
  for(const map of maps)map.svg.setAttribute('viewBox',`${view.x} ${view.y} ${view.w} ${view.h}`);
}
function zoom(factor) {
  const cx=view.x+view.w/2,cy=view.y+view.h/2;
  view.w*=factor;view.h=view.w/2;view.x=cx-view.w/2;view.y=cy-view.h/2;applyView();
}
function tipPosition(map,event) {
  const box=map.host.getBoundingClientRect();
  map.tip.style.left=`${Math.max(7,Math.min(box.width-245,event.clientX-box.left+12))}px`;
  map.tip.style.top=`${Math.max(7,Math.min(box.height-72,event.clientY-box.top+12))}px`;
}
function showTip(map,event,point) {
  const [lon,lat,mag,depth]=point;
  const title=document.createElement('strong');
  title.textContent=`M ${one.format(mag)} · ${depth==null?'profundidad sin dato':`${one.format(depth)} km de profundidad`}`;
  const location=document.createElement('span');
  location.textContent=`${one.format(Math.abs(lat))}° ${lat<0?'S':'N'} · ${one.format(Math.abs(lon))}° ${lon<0?'O':'E'}`;
  map.tip.replaceChildren(title,location);map.tip.hidden=false;tipPosition(map,event);
}
function drawPoints(map) {
  const ns='http://www.w3.org/2000/svg',nodes=[];
  for(const point of data.points[year]) {
    const [lon,lat,mag,depth]=point,x=(lon+180)*1000/360,y=(90-lat)*500/180,r=2.5+(mag-4)*2;
    const c=document.createElementNS(ns,'circle');c.setAttribute('class','point');
    c.setAttribute('cx',x.toFixed(2));c.setAttribute('cy',y.toFixed(2));c.setAttribute('r',r.toFixed(2));
    c.setAttribute('fill',depthColors[depthIndex(depth)]||'#758d9a');
    c.addEventListener('pointerenter',e=>showTip(map,e,point));
    c.addEventListener('pointermove',e=>tipPosition(map,e));
    c.addEventListener('pointerleave',()=>{map.tip.hidden=true;});
    c.addEventListener('click',e=>showTip(map,e,point));
    nodes.push(c);
  }
  map.svg.querySelector('.points').replaceChildren(...nodes);
}
function makeMap(hostId,tipId) {
  const host=$(hostId),tip=$(tipId),svg=$('world-template').content.firstElementChild.cloneNode(true);
  host.append(svg);const map={host,tip,svg};maps.push(map);
  let drag=null;
  svg.addEventListener('pointerdown',e=>{
    if(e.button!==0)return;drag={x:e.clientX,y:e.clientY,vx:view.x,vy:view.y};
    svg.setPointerCapture(e.pointerId);svg.classList.add('dragging');
  });
  svg.addEventListener('pointermove',e=>{
    if(!drag)return;const rect=svg.getBoundingClientRect();
    view.x=drag.vx-(e.clientX-drag.x)*view.w/rect.width;
    view.y=drag.vy-(e.clientY-drag.y)*view.h/rect.height;applyView();tip.hidden=true;
  });
  const end=()=>{drag=null;svg.classList.remove('dragging');};
  svg.addEventListener('pointerup',end);svg.addEventListener('pointercancel',end);
  svg.addEventListener('wheel',e=>{e.preventDefault();zoom(e.deltaY<0?.8:1.25);tip.hidden=true;},{passive:false});
  drawPoints(map);applyView();return map;
}
makeMap('normal-map','normal-tip');makeMap('large-map','large-tip');
function comparison(entry) {
  const box=$('comparison'),info=data.comparison[year];
  if(!info) {
    box.textContent='2024 · primer año del catálogo mostrado';return;
  }
  const delta=(entry.count/info.reference-1)*100;
  box.textContent=`${delta>0?'+':''}${one.format(delta)} % respecto a ${info.label} · ${fmt.format(info.reference)} eventos`;
}
function render(nextYear) {
  year=nextYear;const entry=data.stats[year];$('year').value=String(year);
  $('period').textContent=year===2026?`2026: hasta ${utcLabel(data.cutoff)}`:`${year}: año completo`;
  $('year-summary').textContent=year===2026?`2026 · ene–nov, corte ${utcLabel(data.cutoff)}`:`${year} · año completo`;
  $('count').textContent=fmt.format(entry.count);
  $('strong').textContent=fmt.format(entry.strong);
  $('maximum').textContent=`M ${one.format(entry.max)}`;
  $('median').textContent=`${one.format(entry.median)} km`;
  $('sample').textContent=`Mapa: ${fmt.format(data.points[year].length)} posiciones reales de muestra · KPI y barras: ${fmt.format(entry.count)} IDs`;
  $('sample').title=`Selección por SHA-256 del ID: ${data.sample_method}. La densidad de puntos no equivale a la del catálogo completo.`;
  $('large-sample').textContent=$('sample').textContent;
  $('unassigned').textContent=`${fmt.format(entry.unassigned)} sin país asignado; incluye mar y tierra omitida por la escala cartográfica.`;
  $('unknown-depth').textContent=`Profundidad sin dato: ${fmt.format(entry.depth[3])}.`;
  chart('mag-bars',['M 4–<5','M 5–<6','M 6–<7','M ≥7'],entry.mag);
  chart('depth-bars',['<70 km','70–<300','≥300 km'],entry.depth.slice(0,3));
  comparison(entry);
  for(const map of maps){map.tip.hidden=true;drawPoints(map);}
}
const fromUrl=Number(new URL(location.href).searchParams.get('year'));
render([2024,2025,2026].includes(fromUrl)?fromUrl:2025);
$('year').addEventListener('change',e=>{
  render(Number(e.target.value));
  if(location.protocol!=='file:'){const u=new URL(location.href);u.searchParams.set('year',year);history.replaceState(null,'',u);}
});
document.querySelectorAll('[data-zoom]').forEach(button=>button.addEventListener('click',()=>zoom(button.dataset.zoom==='in'?.75:1/.75)));
const dialog=$('map-dialog'),expand=$('expand-map');
expand.addEventListener('click',()=>{dialog.showModal();$('close-map').focus();});
$('close-map').addEventListener('click',()=>dialog.close());
dialog.addEventListener('close',()=>{maps.forEach(map=>map.tip.hidden=true);setTimeout(()=>expand.focus(),0);});
