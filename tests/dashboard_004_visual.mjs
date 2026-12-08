// Offline Chrome check of the full-fact Atlas, including desktop/mobile captures.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {readFile,mkdir,mkdtemp,realpath,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve,dirname} from 'node:path';
import {pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';

const file=resolve(process.argv[2]||'analytics/notebooks/observatorio-dashboard.html');
const output=resolve(process.argv[3]||'docs/capturas');await mkdir(output,{recursive:true});
const source=await readFile(file,'utf8'),snapshot=JSON.parse(source.match(/<script id="data" type="application\/json">(.*?)<\/script>/s)[1]);
const chromePath='C:/Program Files/Google/Chrome/Application/chrome.exe';
const profile=await mkdtemp(join(await realpath(tmpdir()),'atlas-004-chrome-'));
const chrome=spawn(chromePath,['--headless=new','--remote-debugging-address=127.0.0.1','--remote-debugging-port=0',`--user-data-dir=${profile}`,'--disable-background-networking','--disable-extensions','--no-first-run','--incognito','about:blank'],{windowsHide:true,stdio:'ignore'});
let socket,sequence=0,spawnError;const pending=new Map(),errors=[],external=[];
chrome.on('error',e=>spawnError=e);
async function until(fn,label,ms=20000){const end=Date.now()+ms;while(Date.now()<end){const value=await fn();if(value)return value;await delay(100);}throw Error('Timeout: '+label);}
function send(method,params={}){return new Promise((ok,fail)=>{const id=++sequence,timer=setTimeout(()=>{pending.delete(id);fail(Error('CDP timeout '+method));},15000);pending.set(id,{ok,fail,timer});socket.send(JSON.stringify({id,method,params}));});}
async function evaluate(expression){const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});assert(!r.exceptionDetails,r.exceptionDetails?.exception?.description);return r.result.value;}
async function setFilters(period,mag,country){return evaluate(`(()=>{for(const [id,value] of [['year',${JSON.stringify(period)}],['magnitude',${JSON.stringify(mag)}],['country',${JSON.stringify(country)}]])document.getElementById(id).value=value;document.getElementById('country').dispatchEvent(new Event('change'));return window.__atlasState;})()`);}
function oracle(period,mag,country){
  const start=period==='all'?Date.UTC(2024,0,1):Date.UTC(+period,0,1),end=period==='all'||period==='2026'?Date.UTC(2026,11,1):Date.UTC(+period+1,0,1);
  const events=snapshot.events.filter(e=>e[0]>=start&&e[0]<end&&(mag==='all'||(mag==='6plus'?e[1]>=6:mag==='7'?e[1]>=7:e[1]>=+mag&&e[1]<+mag+1))&&(country==='all'||(country==='NONE'?e[5]===null:e[5]===country)));
  const magBins=[0,0,0,0],depthBins=[0,0,0,0],months=new Map();
  for(const e of events){magBins[e[1]<5?0:e[1]<6?1:e[1]<7?2:3]++;depthBins[e[2]===null?3:e[2]<70?0:e[2]<300?1:2]++;const month=new Date(e[0]).toISOString().slice(0,7);months.set(month,(months.get(month)||0)+1);}
  return {count:events.length,strong:events.filter(e=>e[1]>=6).length,unassigned:events.filter(e=>e[5]===null).length,magBins,depthBins,mapPoints:Math.min(360,events.length),months};
}
async function capture(name,width,height,mobile){
  await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile});
  const began=Date.now();await send('Page.navigate',{url:pathToFileURL(file).href});
  await until(()=>evaluate("document.readyState==='complete' && window.__atlasState?.count===18302"),name);
  const loadMs=Date.now()-began;
  const layout=await evaluate("({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,heap:performance.memory?.usedJSHeapSize||null,state:window.__atlasState})");
  assert(layout.scrollWidth<=width+1,`${name} overflow: ${JSON.stringify(layout)}`);
  assert.equal(layout.state.count,snapshot.stats[2025].count);
  const picture=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:{x:0,y:0,width,height:layout.height,scale:1}});
  await writeFile(join(output,name+'.png'),Buffer.from(picture.data,'base64'));
  return {width,loadMs,heapMiB:layout.heap?+(layout.heap/1048576).toFixed(1):null,renderMs:+layout.state.renderMs.toFixed(1),height:layout.height};
}
try{
  const port=await until(async()=>{if(spawnError)throw spawnError;if(chrome.exitCode!==null)throw Error('Chrome exited '+chrome.exitCode);try{return (await readFile(join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0];}catch(e){if(e.code!=='ENOENT')throw e;}},'CDP port');
  const pages=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  socket=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);
  socket.addEventListener('message',e=>{const m=JSON.parse(e.data);if(pending.has(m.id)){const p=pending.get(m.id);pending.delete(m.id);clearTimeout(p.timer);m.error?p.fail(Error(m.error.message)):p.ok(m.result);}if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.text);if(m.method==='Network.requestWillBeSent'&&/^https?:/.test(m.params.request.url))external.push(m.params.request.url);});
  await new Promise((ok,fail)=>{socket.addEventListener('open',ok,{once:true});socket.addEventListener('error',fail,{once:true});});
  await send('Page.enable');await send('Runtime.enable');await send('Network.enable');
  const desktop=await capture('atlas-004-escritorio',1440,900,false);
  const mobile=await capture('atlas-004-movil',390,844,true);
  const combos=[['2024','all','all'],['2026','6plus','NONE'],['2025','5','USA'],['all','7','all'],['2024','7','ESP']];
  const tested=[];
  for(const combo of combos){const actual=await setFilters(...combo),expected=oracle(...combo);for(const field of ['count','strong','unassigned','mapPoints'])assert.equal(actual[field],expected[field],combo.join('/'));assert.deepEqual(actual.magBins,expected.magBins);assert.deepEqual(actual.depthBins,expected.depthBins);assert.equal(actual.monthly.counts.reduce((a,b)=>a+b),expected.count);assert.equal(await evaluate("document.querySelectorAll('#normal-map .point').length"),expected.mapPoints);assert.equal(await evaluate("document.querySelectorAll('#conclusions li').length"),3);tested.push({combo,count:actual.count,renderMs:+actual.renderMs.toFixed(1)});}
  assert.equal((await setFilters('2025','all','all')).count,snapshot.stats[2025].count);
  const dialog=await evaluate("(()=>{document.getElementById('expand-map').click();return {open:document.getElementById('map-dialog').open,points:document.querySelectorAll('#large-map .point').length};})()");
  assert.deepEqual(dialog,{open:true,points:360});
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
  console.log(JSON.stringify({bytes:Buffer.byteLength(source),events:snapshot.events.length,desktop,mobile,tested,externalRequests:external.length,exceptions:errors.length}));
}finally{
  socket?.close();if(chrome.exitCode===null&&chrome.pid){chrome.kill();await until(()=>chrome.exitCode!==null||chrome.signalCode!==null,'Chrome shutdown',5000);}
  const checked=await realpath(profile);assert.equal(dirname(checked),await realpath(tmpdir()));await rm(checked,{recursive:true,force:true,maxRetries:5,retryDelay:200});
}
