// Inspect the exported autonomous dashboard in Chrome and save full-page views.
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {mkdir, mkdtemp, readFile, realpath, rm, writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {dirname, join, resolve} from "node:path";
import {setTimeout as delay} from "node:timers/promises";
import {pathToFileURL} from "node:url";

const chromePath = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const targetInput = process.argv[2] || "analytics/notebooks/observatorio-dashboard.html";
const remote = /^https?:\/\//.test(targetInput);
const target = remote ? targetInput : resolve(targetInput);
const output = resolve(process.argv[3] || "design-proposals");
await mkdir(output,{recursive:true});
const response=remote ? await fetch(target) : null;
if(response) assert.equal(response.status,200,"public URL must be anonymous and reachable");
const source=remote ? await response.text() : await readFile(target,"utf8");
const embedded=source.match(/<script id="data" type="application\/json">(.*?)<\/script>/s);
assert(embedded,"snapshot data missing");
const snapshot=JSON.parse(embedded[1]);
const formatted=n=>new Intl.NumberFormat("es-ES").format(n);
const pct=(current,previous)=>new Intl.NumberFormat("es-ES",{minimumFractionDigits:1,maximumFractionDigits:1}).format((current/previous-1)*100);
const signedPct=(current,previous)=>`${current>previous?'+':''}${pct(current,previous)}`;
const tempRoot = await realpath(tmpdir());
const profile = await mkdtemp(join(tempRoot, "observatorio-e-chrome-"));
const chrome = spawn(chromePath, [
    "--headless=new", "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0",
    `--user-data-dir=${profile}`, "--disable-background-networking", "--disable-extensions",
    "--no-first-run", "--incognito", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "about:blank"
], {windowsHide:true, stdio:"ignore"});

let spawnError, socket, sequence = 0;
const pending = new Map(), exceptions = [], external = [];
chrome.on("error", error => { spawnError = error; });

async function until(fn, description, ms=20000) {
    const deadline = Date.now()+ms;
    while (Date.now()<deadline) {
        const value = await fn();
        if (value) return value;
        await delay(120);
    }
    throw new Error(`Timed out: ${description}`);
}
function send(method, params={}) {
    return new Promise((ok,fail) => {
        const id=++sequence;
        const timer=setTimeout(()=>{pending.delete(id);fail(new Error(`DevTools timeout: ${method}`));},15000);
        pending.set(id,{ok,fail,timer});
        socket.send(JSON.stringify({id,method,params}));
    });
}
async function evaluate(expression) {
    const result=await send("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});
    assert(!result.exceptionDetails, result.exceptionDetails?.exception?.description);
    return result.result.value;
}
async function view(name,width,height,mobile) {
    await send("Emulation.setDeviceMetricsOverride",{width,height,deviceScaleFactor:1,mobile});
    await send("Page.navigate",{url:remote?target:pathToFileURL(target).href});
    await until(()=>evaluate(`document.readyState==='complete' && document.querySelectorAll('#normal-map .point').length===${snapshot.points[2025].length}`),name);
    const layout=await evaluate(`({viewport:innerWidth,scrollWidth:document.documentElement.scrollWidth,
        height:document.documentElement.scrollHeight,count:document.getElementById('count').textContent,
        mapWidth:Math.round(document.querySelector('#normal-map svg').getBoundingClientRect().width),
        mapHeight:Math.round(document.querySelector('#normal-map svg').getBoundingClientRect().height)})`);
    assert.equal(layout.viewport,width);
    assert(layout.scrollWidth<=width+1,`${name} horizontal overflow: ${JSON.stringify(layout)}`);
    assert.equal(layout.count,formatted(snapshot.stats[2025].count));
    const screenshot=await send("Page.captureScreenshot",{format:"png",captureBeyondViewport:true,
        clip:{x:0,y:0,width,height:layout.height,scale:1}});
    await writeFile(join(output,`${name}.png`),Buffer.from(screenshot.data,"base64"));
    return layout;
}

try {
    const port=await until(async()=>{
        if(spawnError) throw spawnError;
        if(chrome.exitCode!==null) throw new Error(`Chrome exited: ${chrome.exitCode}`);
        try { return (await readFile(join(profile,"DevToolsActivePort"),"utf8")).split("\n")[0]; }
        catch(error) { if(error.code!=="ENOENT") throw error; }
    },"Chrome DevTools port");
    const pages=await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
    socket=new WebSocket(pages.find(page=>page.type==="page").webSocketDebuggerUrl);
    socket.addEventListener("message",event=>{
        const message=JSON.parse(event.data);
        if(pending.has(message.id)) {
            const item=pending.get(message.id); pending.delete(message.id); clearTimeout(item.timer);
            if(message.error) item.fail(new Error(message.error.message)); else item.ok(message.result);
        }
        if(message.method==="Runtime.exceptionThrown") exceptions.push(message.params.exceptionDetails.text);
        if(message.method==="Network.requestWillBeSent" && /^https?:/.test(message.params.request.url) &&
            (!remote || new URL(message.params.request.url).origin!==new URL(target).origin)) external.push(message.params.request.url);
    });
    await new Promise((ok,fail)=>{socket.addEventListener("open",ok,{once:true});socket.addEventListener("error",fail,{once:true});});
    await send("Page.enable"); await send("Runtime.enable"); await send("Network.enable");
    const desktop=await view("e-integrado-escritorio",1440,900,false);
    const intermediate=await view("e-integrado-intermedia",850,900,false);
    const mobile=await view("e-integrado-movil",390,844,true);
    const initial=await evaluate(`(() => ({
        comparison:document.getElementById('comparison').textContent,
        mag:[...document.querySelectorAll('#mag-bars .bar-value')].map(e=>Number(e.textContent.replaceAll('.',''))),
        depth:[...document.querySelectorAll('#depth-bars .bar-value')].map(e=>Number(e.textContent.replaceAll('.',''))),
        unknown:document.getElementById('unknown-depth').textContent,
        legend:document.querySelector('.map-legend').getBoundingClientRect().bottom<=document.querySelector('.map-surface').getBoundingClientRect().bottom
    }))()`);
    assert.equal(initial.comparison,`${signedPct(snapshot.stats[2025].count,snapshot.stats[2024].count)} % respecto a 2024 completo · ${formatted(snapshot.stats[2024].count)} eventos`);
    assert.equal(initial.mag.reduce((a,b)=>a+b),snapshot.stats[2025].count);
    assert.equal(initial.depth.reduce((a,b)=>a+b),snapshot.stats[2025].count-snapshot.stats[2025].depth[3]);
    assert.match(initial.unknown,new RegExp(`Profundidad sin dato: ${formatted(snapshot.stats[2025].depth[3])}`));
    assert(initial.legend);
    assert(!source.includes('compare-track'),"comparison still contains a progress bar");
    assert.match(await evaluate("document.getElementById('generated').textContent"),/Instantánea generada .* UTC/);
    await evaluate("document.getElementById('year').focus()");
    await send('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowUp',code:'ArrowUp',windowsVirtualKeyCode:38});
    await send('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowUp',code:'ArrowUp',windowsVirtualKeyCode:38});
    await until(()=>evaluate(`document.getElementById('count').textContent==='${formatted(snapshot.stats[2024].count)}'`),'keyboard year selection');
    const focusStyle=await evaluate(`(() => {const e=document.getElementById('year');
        return {visible:e.matches(':focus-visible'),outline:getComputedStyle(e).outlineWidth};})()`);
    assert(focusStyle.visible && parseFloat(focusStyle.outline)>=3,`year focus is not visible: ${JSON.stringify(focusStyle)}`);
    await send('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowDown',code:'ArrowDown',windowsVirtualKeyCode:40});
    await send('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowDown',code:'ArrowDown',windowsVirtualKeyCode:40});
    await until(()=>evaluate(`document.getElementById('count').textContent==='${formatted(snapshot.stats[2025].count)}'`),'keyboard year restoration');
    const mobileExpanded=await evaluate(`(() => {document.getElementById('expand-map').click();
        return {open:document.getElementById('map-dialog').open,
                points:document.querySelectorAll('#large-map .point').length};})()`);
    assert.deepEqual(mobileExpanded,{open:true,points:snapshot.points[2025].length});
    await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
    await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
    await until(()=>evaluate("!document.getElementById('map-dialog').open && document.activeElement.id==='expand-map'"),'mobile Escape and focus');
    await send("Emulation.setDeviceMetricsOverride",{width:1440,height:900,deviceScaleFactor:1,mobile:false});
    const hoverTarget=await evaluate(`(() => {
        for (const point of document.querySelectorAll('#normal-map .point')) {
            const r=point.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
            if (x>30 && x<1400 && y>200 && y<890 &&
                document.elementFromPoint(x,y)?.classList.contains('point')) return {x,y};
        }
        return null;
    })()`);
    assert(hoverTarget,'no visible map point could receive pointer events');
    await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:hoverTarget.x,y:hoverTarget.y});
    await until(()=>evaluate("!document.getElementById('normal-tip').hidden"),'real pointer tooltip');
    const hoverText=await evaluate("document.getElementById('normal-tip').textContent");
    assert.match(hoverText,/M .*profundidad/);
    const yearChange=await evaluate(`(() => {const y=document.getElementById('year');
        y.value='2024';y.dispatchEvent(new Event('change',{bubbles:true}));
        return {count:document.getElementById('count').textContent,
                points:document.querySelectorAll('#normal-map .point').length,
                period:document.getElementById('period').textContent};})()`);
    assert.deepEqual(yearChange,{count:formatted(snapshot.stats[2024].count),points:snapshot.points[2024].length,period:"2024: año completo"});
    assert.match(await evaluate("document.getElementById('comparison').textContent"),/primer año del catálogo/);
    const cutoffChange=await evaluate(`(() => {const y=document.getElementById('year');
        y.value='2026';y.dispatchEvent(new Event('change',{bubbles:true}));
        return {count:document.getElementById('count').textContent,
                points:document.querySelectorAll('#normal-map .point').length,
                period:document.getElementById('period').textContent};})()`);
    assert.deepEqual(cutoffChange,{count:formatted(snapshot.stats[2026].count),points:snapshot.points[2026].length,period:"2026: hasta 2026-12-01 00:00 UTC"});
    assert.equal(await evaluate("document.getElementById('comparison').textContent"),
        `${signedPct(snapshot.stats[2026].count,snapshot.comparison[2026].reference)} % respecto a ene–nov 2025 · ${formatted(snapshot.comparison[2026].reference)} eventos`);
    const cutoffBars=await evaluate(`({mag:[...document.querySelectorAll('#mag-bars .bar-value')].map(e=>Number(e.textContent.replaceAll('.',''))),
        depth:[...document.querySelectorAll('#depth-bars .bar-value')].map(e=>Number(e.textContent.replaceAll('.','')))})`);
    assert.equal(cutoffBars.mag.reduce((a,b)=>a+b),snapshot.stats[2026].count);
    assert.equal(cutoffBars.depth.reduce((a,b)=>a+b),snapshot.stats[2026].count-snapshot.stats[2026].depth[3]);
    const zoomResult=await evaluate(`(() => {
        document.querySelector('.map-actions [data-zoom="in"]').click();
        const zoomed=Number(document.querySelector('#normal-map svg').getAttribute('viewBox').split(' ')[2]);
        document.querySelector('.map-actions [data-zoom="out"]').click();
        const restored=Number(document.querySelector('#normal-map svg').getAttribute('viewBox').split(' ')[2]);
        return {zoomed,restored};})()`);
    assert(zoomResult.zoomed<1000 && zoomResult.restored===1000);
    const expanded=await evaluate(`(() => {document.getElementById('expand-map').click();
        return {open:document.getElementById('map-dialog').open,
                points:document.querySelectorAll('#large-map .point').length};})()`);
    assert.deepEqual(expanded,{open:true,points:snapshot.points[2026].length});
    await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
    await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
    await until(()=>evaluate("!document.getElementById('map-dialog').open"),'Escape closes map');
    await until(()=>evaluate("document.activeElement.id==='expand-map'"),'focus returns to expand button');
    const exitFocus=await evaluate("document.activeElement.id");
    assert.equal(exitFocus,'expand-map');
    assert.deepEqual(exceptions,[]);
    assert.deepEqual(external,[]);
    console.log(JSON.stringify({remote,incognito:true,desktop,intermediate,mobile,initial,mobileExpanded,yearChange,cutoffChange,cutoffBars,zoomResult,hoverText,expanded,escapeClosed:true,externalRequests:external.length,errors:exceptions.length}));
} finally {
    socket?.close();
    if(chrome.exitCode===null && chrome.pid) {
        chrome.kill();
        await until(()=>chrome.exitCode!==null || chrome.signalCode!==null,"Chrome shutdown",5000);
    }
    const checked=await realpath(profile);
    assert.equal(dirname(checked),tempRoot);
    await rm(checked,{recursive:true,force:true,maxRetries:5,retryDelay:200});
}
