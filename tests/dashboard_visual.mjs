// Test a local exported dashboard with Chromium, using its DevTools protocol.
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {mkdir, mkdtemp, readFile, realpath, rm, writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {dirname, join, resolve} from "node:path";
import {setTimeout as delay} from "node:timers/promises";
import {pathToFileURL} from "node:url";

const [browser, htmlPath, output] = process.argv.slice(2);
assert(browser && htmlPath && output, "Usage: node tests/dashboard_visual.mjs <chrome> <html> <report-dir>");
const root = await realpath(tmpdir());
const profile = await mkdtemp(join(root, "observatorio-visual-"));
const pageUrl = pathToFileURL(resolve(htmlPath)).href;
await mkdir(output, {recursive:true});

const chrome = spawn(browser, [
    "--headless=new", "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0",
    `--user-data-dir=${profile}`, "--disable-background-networking", "--disable-extensions",
    "--no-first-run", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "about:blank"
], {windowsHide:true,stdio:"ignore"});
let spawnError;
chrome.on("error", error => { spawnError = error; });

async function until(fn, description, ms = 20000) {
    const expires = Date.now() + ms;
    while (Date.now() < expires) {
        const result = await fn();
        if (result) return result;
        await delay(120);
    }
    throw new Error(`Timed out: ${description}`);
}

let socket;
let sequence = 0;
const pending = new Map(), exceptions = [], external = [];

function send(method, params = {}) {
    return new Promise((resolve,reject) => {
        const id = ++sequence;
        const timer = setTimeout(() => { pending.delete(id); reject(new Error(`DevTools timeout: ${method}`)); }, 15000);
        pending.set(id, {resolve,reject,timer});
        socket.send(JSON.stringify({id,method,params}));
    });
}

async function evaluate(expression) {
    const result = await send("Runtime.evaluate", {expression,returnByValue:true,awaitPromise:true});
    assert(!result.exceptionDetails, result.exceptionDetails?.exception?.description);
    return result.result.value;
}

async function screenshot(name, width, height, mobile) {
    await send("Emulation.setDeviceMetricsOverride", {width,height,deviceScaleFactor:1,mobile});
    await send("Page.navigate", {url:pageUrl});
    await until(() => evaluate("document.readyState === 'complete' && document.querySelectorAll('.js-plotly-plot').length === 5 && !!document.getElementById('world')._fullLayout"), `five charts on ${name}`);
    const layout = await evaluate("({body:document.body.scrollWidth, viewport:window.innerWidth, height:document.body.scrollHeight, count:document.getElementById('count').textContent})");
    assert.equal(layout.viewport,width);
    const rendered = await send("Page.captureScreenshot", {format:"png",captureBeyondViewport:true,
        clip:{x:0,y:0,width,height:layout.height,scale:1}});
    await writeFile(join(output,`${name}.png`),Buffer.from(rendered.data,"base64"));
    if (layout.body > layout.viewport + 1) {
        const overflow = await evaluate(`Array.from(document.querySelectorAll('body *'), e=>({tag:e.tagName,
            id:e.id, className:e.getAttribute('class'), right:Math.round(e.getBoundingClientRect().right)}))
            .filter(r=>r.right>window.innerWidth+1).sort((a,b)=>b.right-a.right).slice(0,8)`);
        throw new Error(`${name} horizontal overflow: ${JSON.stringify({layout,overflow})}`);
    }
    return layout;
}

try {
    const port = await until(async () => {
        if (spawnError) throw spawnError;
        if (chrome.exitCode !== null) throw new Error(`Chromium exited with code ${chrome.exitCode}`);
        try { return (await readFile(join(profile,"DevToolsActivePort"),"utf8")).split("\n")[0]; }
        catch (error) { if (error.code !== "ENOENT") throw error; }
    }, "Chromium DevTools port");
    const pages = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
    socket = new WebSocket(pages.find(p => p.type === "page").webSocketDebuggerUrl);
    socket.addEventListener("message", event => {
        const message = JSON.parse(event.data);
        if (pending.has(message.id)) {
            const item = pending.get(message.id);
            pending.delete(message.id);
            clearTimeout(item.timer);
            if (message.error) item.reject(new Error(message.error.message));
            else item.resolve(message.result);
        }
        if (message.method === "Runtime.exceptionThrown") exceptions.push(message.params.exceptionDetails.text);
        if (message.method === "Network.requestWillBeSent" && /^https?:/.test(message.params.request.url))
            external.push(message.params.request.url);
    });
    await new Promise((resolve,reject) => {
        socket.addEventListener("open",resolve,{once:true});
        socket.addEventListener("error",reject,{once:true});
    });
    await send("Page.enable");
    await send("Runtime.enable");
    await send("Network.enable");

    const desktop = await screenshot("escritorio",1440,1000,false);
    const mobile = await screenshot("movil",390,844,true);
    assert.equal(desktop.count,mobile.count);
    assert.match(await evaluate("document.getElementById('generated').textContent"),
        /^Instantánea generada · \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC$/);
    const checks = await evaluate(`(() => {
        const s = JSON.parse(document.getElementById('snapshot').textContent);
        const world = document.getElementById('world');
        const history = s.events.historical;
        const monthly = document.getElementById('monthly').data;
        return {total:history.length, coverage:s.coverage.filter(r=>r[3]!=null).length,
                monthlyTotal:monthly.flatMap(t=>t.y).reduce((sum,n)=>sum+(n ?? 0),0),
                magnitudeTotal:document.getElementById('magnitudes').data[0].x.length,
                depthTotal:document.getElementById('depths').data[0].x.length,
                depthExpected:history.filter(r=>r[3]!=null).length,
                unassigned:Number(document.getElementById('unassigned-detail').textContent.split(' de ')[0].replace(/\\D/g,'')),
                unassignedExpected:history.filter(r=>r[6]==null).length,
                decemberOutsideCutoff:monthly.find(t=>t.name==='2026').y[11]===null,
                mapPoints:world.data[1].x.length, mapType:world.data[1].type,
                latitudeRange:world._fullLayout.yaxis.range};
    })()`);
    assert(checks.total > 0 && checks.coverage > 0 && checks.decemberOutsideCutoff);
    assert.equal(checks.monthlyTotal,checks.total);
    assert.equal(checks.magnitudeTotal,checks.total);
    assert.equal(checks.depthTotal,checks.depthExpected);
    assert.equal(checks.unassigned,checks.unassignedExpected);
    assert(checks.mapPoints > 0 && checks.mapPoints <= checks.total);
    assert.equal(checks.mapType,"scattergl");
    assert.deepEqual(checks.latitudeRange,[-90,90]);
    const zoom = await evaluate(`(async () => {
        const world=document.getElementById('world');
        await Plotly.relayout(world,{'xaxis.range':[-30,30]});
        return world.layout.xaxis.range;
    })()`);
    assert.deepEqual(zoom,[-30,30]);

    const country = await evaluate(`(() => {
        const control=document.getElementById('country');
        control.value='__none__'; control.dispatchEvent(new Event('change',{bubbles:true}));
        const expected=JSON.parse(document.getElementById('snapshot').textContent).events.historical.filter(r=>r[6]==null).length;
        return {count:Number(document.getElementById('count').textContent.replace(/\\D/g,'')), expected,
                title:document.getElementById('world-title').textContent};
    })()`);
    assert.equal(country.count,country.expected);
    assert.match(country.title,/Sin país asignado/);
    await evaluate("document.getElementById('reset-filters').click()");
    assert.equal(await evaluate("document.getElementById('count').textContent"),desktop.count);
    const period = await evaluate(`(() => {
        document.getElementById('start').value='2024-01-01';
        document.getElementById('end').value='2024-01-31';
        const depth=document.getElementById('depth-max');
        depth.value='70'; depth.dispatchEvent(new Event('change',{bubbles:true}));
        const expected=JSON.parse(document.getElementById('snapshot').textContent).events.historical.filter(r=>
            r[1]>=Date.UTC(2024,0,1)&&r[1]<Date.UTC(2024,1,1)&&r[3]!=null&&r[3]<=70).length;
        return {count:Number(document.getElementById('count').textContent.replace(/\\D/g,'')), expected,
                title:document.getElementById('depths-title').textContent};
    })()`);
    assert.equal(period.count,period.expected);
    assert.match(period.title,/70 km.*2024-01-01 a 2024-01-31 UTC/);
    await evaluate("document.getElementById('reset-filters').click()");
    const empty = await evaluate(`(() => {
        document.getElementById('mag').value='15';
        document.getElementById('mag').dispatchEvent(new Event('change',{bubbles:true}));
        return [document.getElementById('count').textContent,document.getElementById('world').textContent];
    })()`);
    assert.equal(empty[0],"0");
    assert.match(empty[1],/Sin datos/);
    await evaluate("document.getElementById('reset-filters').click()");
    const live = await evaluate(`(() => {
        const c=document.getElementById('cohort');
        c.value='live';c.dispatchEvent(new Event('change',{bubbles:true}));
        return document.getElementById('selection').textContent;
    })()`);
    assert.match(live,/\bLive al generar\b/);
    assert.deepEqual(exceptions,[]);
    assert.deepEqual(external,[]);
    console.log(JSON.stringify({desktop,mobile,...checks, externalRequests:external.length, errors:exceptions.length}));
} finally {
    socket?.close();
    if (chrome.exitCode === null && chrome.pid) {
        chrome.kill();
        await until(() => chrome.exitCode !== null || chrome.signalCode !== null, "Chromium shutdown",5000);
    }
    const finalProfile = await realpath(profile);
    assert.equal(dirname(finalProfile),root);
    await rm(finalProfile,{recursive:true,force:true,maxRetries:5,retryDelay:200});
}
