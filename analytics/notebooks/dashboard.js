"use strict";

const snapshot = JSON.parse(document.getElementById("snapshot").textContent);
const byId = id => document.getElementById(id);
const set = (id, value) => { byId(id).textContent = value; };
const names = {historical: "Histórico", live: "Live al generar", replay: "Replay"};
const monthLabels = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];
const integer = new Intl.NumberFormat("es-ES", {useGrouping: "always"});
const decimal = new Intl.NumberFormat("es-ES", {maximumFractionDigits: 2});
const percentage = new Intl.NumberFormat("es-ES", {style: "percent", maximumFractionDigits: 1});
const day = 86400000;
const cutoff = Date.parse(snapshot.cutoff);
const date = value => new Date(value).toISOString().slice(0, 10);
const labelTime = value => new Date(value).toISOString().slice(0, 16).replace("T", " ") + " UTC";
const monthStart = (year, month) => Date.UTC(year, month, 1);
const fmt = value => value == null ? "—" : decimal.format(value);
const escapeText = text => String(text).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const plotConfig = {responsive: true, displaylogo: false, displayModeBar: false};
const colors = ["#087487", "#ad471c", "#624fa4"];

set("cutoff", `Corte histórico exclusivo · ${labelTime(cutoff)}`);
set("generated", `Instantánea generada · ${labelTime(snapshot.generated_at)}`);

function showCoverage() {
    const years = snapshot.years.map(year => {
        const windows = snapshot.coverage.filter(w => w[0] === year);
        if (!windows.length) return `${year} · sin plan registrado`;
        const complete = windows.filter(w => w[3] != null);
        const source = complete.length && complete.every(w => w[4] === "legacy-2025") ? " · copia verificada" : "";
        return `${year} · ${complete.length}/${windows.length} intervalos${source}`;
    });
    set("coverage", `Cobertura histórica verificada — ${years.join("   |   ")}`);
}

function setDataset() {
    const cohort = byId("cohort").value;
    const rows = snapshot.events[cohort];
    const start = cohort === "historical" ? monthStart(snapshot.years[0],0) : rows[0]?.[1];
    const end = cohort === "historical" ? cutoff - 1 : rows.at(-1)?.[1];
    byId("start").value = start == null ? "" : date(start);
    byId("end").value = end == null ? "" : date(end);
    const countries = new Map(rows.filter(r => r[6] != null && r[7] != null).map(r => [r[6], r[7]]));
    const sorted = [...countries].sort((a,b) => a[1].localeCompare(b[1], "es"));
    byId("country").replaceChildren(new Option("Todos", ""), new Option("Sin país asignado", "__none__"),
        ...sorted.map(([code, name]) => new Option(name, code)));
}

function filterSelection() {
    const cohort = byId("cohort").value;
    const from = byId("start").value, to = byId("end").value;
    const start = from ? Date.parse(`${from}T00:00:00Z`) : -Infinity;
    const end = to ? Date.parse(`${to}T00:00:00Z`) + day : Infinity;
    const number = id => byId(id).value === "" ? null : Number(byId(id).value);
    const mag = number("mag"), min = number("depth-min"), max = number("depth-max");
    const country = byId("country").value;
    const countryLabel = byId("country").selectedOptions[0].textContent;
    const invalid = start >= end ? "La fecha inicial debe ser anterior o igual a la final." :
        min != null && max != null && min > max ? "La profundidad mínima supera a la máxima." : "";
    const title = [names[cohort], mag == null ? "Todas las magnitudes" : `M ≥ ${fmt(mag)}`];
    if (country) title.push(countryLabel);
    if (min != null || max != null) title.push(`${min ?? "−∞"} a ${max ?? "∞"} km`);
    if (from && to) title.push(`${from} a ${to} UTC`);
    const rows = invalid ? [] : snapshot.events[cohort].filter(([,time,magnitude,depth,,,code]) =>
        time >= start && time < end && (mag == null || magnitude != null && magnitude >= mag) &&
        (min == null || depth != null && depth >= min) && (max == null || depth != null && depth <= max) &&
        (!country || (country === "__none__" ? code == null : country === code)));
    return {cohort, start, end, rows, invalid, title: title.join(" · ")};
}

function metrics(rows) {
    let maximum = null, unassigned = 0;
    const depths = [];
    for (const [,,mag,depth,,,code] of rows) {
        if (mag != null && (maximum == null || mag > maximum)) maximum = mag;
        if (depth != null) depths.push(depth);
        if (code == null) unassigned++;
    }
    depths.sort((a,b) => a-b);
    const middle = Math.floor(depths.length / 2);
    const median = depths.length ? (depths[middle] + depths[Math.floor((depths.length - 1) / 2)]) / 2 : null;
    set("count", integer.format(rows.length));
    set("maximum", fmt(maximum));
    set("median", median == null ? "—" : `${fmt(median)} km`);
    set("depth-detail", `${integer.format(depths.length)} con profundidad`);
    set("unassigned", rows.length ? percentage.format(unassigned / rows.length) : "—");
    set("unassigned-detail", `${integer.format(unassigned)} de ${integer.format(rows.length)} eventos`);
}

function plot(id, traces, layout = {}, config = {}) {
    const el = byId(id);
    if (!traces.length) {
        if (el._fullLayout) Plotly.purge(el);
        el.classList.add("empty");
        el.textContent = "Sin datos para esta selección.";
        return;
    }
    if (el.classList.contains("empty")) el.textContent = "";
    el.classList.remove("empty");
    return Plotly.react(el, traces, {
        height: 276, margin: {t: 13, r: 12, b: 48, l: 56},
        font: {family:"system-ui, sans-serif", color:"#172e3b", size:12},
        paper_bgcolor:"#fff", plot_bgcolor:"#f6fafb", hoverlabel:{namelength:-1},
        ...layout
    }, {...plotConfig,...config});
}

function covered(start, end) {
    let next = start;
    for (const [,a,b,count] of snapshot.coverage) {
        if (count == null || b <= next) continue;
        if (a > next) break;
        next = b;
        if (next >= end) return true;
    }
    return false;
}

function monthly(selection) {
    const totals = new Map();
    for (const row of selection.rows) {
        const time = new Date(row[1]);
        const key = monthStart(time.getUTCFullYear(),time.getUTCMonth());
        totals.set(key,(totals.get(key) || 0) + 1);
    }
    const history = selection.cohort === "historical";
    const years = history ? snapshot.years : [...new Set(selection.rows.map(r => new Date(r[1]).getUTCFullYear()))].sort();
    return years.map((year,index) => ({
        type:"scatter", mode:"lines+markers", name:String(year), x:monthLabels,
        line:{color:colors[index % colors.length],width:2.5}, connectgaps:false,
        hovertemplate:"%{x}: %{y} eventos<extra>%{fullData.name}</extra>",
        y:monthLabels.map((_,month) => {
            const begin = monthStart(year,month);
            const a = Math.max(begin,selection.start), b = Math.min(monthStart(year,month+1),selection.end);
            return a >= b || history && !covered(a,b) ? null : (totals.get(begin) || 0);
        })
    })).filter(trace => trace.y.some(value => value != null));
}

function distribution(id, values, units, color, bins) {
    const valid = values.filter(v => v != null);
    const traces = valid.length ? [{type:"histogram", x:valid, marker:{color}, ...(bins ? {xbins:{size:bins}} : {}),
        hovertemplate:"%{x}: %{y} eventos<extra></extra>"}] : [];
    return plot(id,traces,{xaxis:{title:{text:units},automargin:true}, yaxis:{title:{text:"Eventos"},rangemode:"tozero"},bargap:.08});
}

function countries(rows) {
    const counts = new Map();
    for (const row of rows) if (row[6] != null && row[7] != null) {
        counts.set(row[7],(counts.get(row[7]) || 0) + 1);
    }
    const items = [...counts].sort((a,b) => b[1]-a[1] || a[0].localeCompare(b[0],"es")).slice(0,10).reverse();
    return plot("countries",items.length ? [{type:"bar",orientation:"h",marker:{color:"#087487"},
        y:items.map(r=>escapeText(r[0])),x:items.map(r=>r[1]),hovertemplate:"%{y}: %{x} eventos<extra></extra>"}] : [],
        {margin:{t:10,r:12,b:42,l:16}, height:350, xaxis:{title:{text:"Eventos"}}, yaxis:{automargin:true}});
}

function world(rows) {
    const coordinates = rows.filter(r => r[4] != null && r[5] != null);
    const maxPoints = 6500;
    const sample = coordinates.length <= maxPoints ? coordinates :
        Array.from({length:maxPoints}, (_,i) => coordinates[Math.floor(i * coordinates.length / maxPoints)]);
    set("map-detail", `${integer.format(sample.length)} de ${integer.format(coordinates.length)} eventos geolocalizados. Arrastra para ampliar o usa los controles.`);
    if (!sample.length) return plot("world",[]);
    const [lon,lat] = snapshot.outline;
    const height = Math.max(230, Math.min(350, Math.round(byId("world").clientWidth / 2) + 60));
    return plot("world", [
        {type:"scatter",mode:"lines",x:lon,y:lat,line:{color:"#91aeb4",width:.8},hoverinfo:"skip",showlegend:false},
        {type:"scattergl",mode:"markers",x:sample.map(r=>r[4]),y:sample.map(r=>r[5]),
            marker:{size:5,color:sample.map(r=>r[2] ?? 0),colorscale:[[0,"#057e9a"],[.65,"#ae5327"],[1,"#8e1733"]],opacity:.76},
            text:sample.map(r=>`${escapeText(r[0])}<br>${labelTime(r[1])}<br>M ${fmt(r[2])} · ${fmt(r[3])} km<br>${escapeText(r[7] ?? "Sin país")}`),
            hovertemplate:"%{text}<extra></extra>",showlegend:false}
    ], {height, margin:{t:12,r:12,b:38,l:36},dragmode:"zoom",plot_bgcolor:"#eaf3f5",
        xaxis:{range:[-180,180],constrain:"domain",title:{text:"Longitud (°)"},zeroline:false},
        yaxis:{range:[-90,90],constrain:"domain",title:{text:"Latitud (°)"},scaleanchor:"x",scaleratio:1,zeroline:false}},
        {displayModeBar:true,modeBarButtonsToRemove:["toImage","lasso2d","select2d","autoScale2d"]});
}

function render() {
    const selection = filterSelection();
    const {rows,title,invalid} = selection;
    set("selection", invalid || `${integer.format(rows.length)} eventos · ${title}`);
    metrics(rows);
    for (const [id,label] of Object.entries({monthly:"Evolución mensual por año",magnitudes:"Magnitudes",
            depths:"Profundidades",countries:"Países y regiones",world:"Mapa mundial"})) {
        set(`${id}-title`,`${label} — ${title}`);
    }
    plot("monthly", invalid ? [] : monthly(selection), {height:296,
        xaxis:{title:{text:"Mes UTC"},tickangle:0,tickfont:{size:10}}, yaxis:{title:{text:"Eventos"},rangemode:"tozero"},
        legend:{orientation:"h",x:0,y:1.16}});
    distribution("magnitudes",rows.map(r=>r[2]),"Magnitud USGS",colors[0],.25);
    distribution("depths",rows.map(r=>r[3]),"Profundidad (km)",colors[2],25);
    countries(rows);
    world(rows);
}

byId("filters").addEventListener("submit", event=>event.preventDefault());
byId("filters").addEventListener("change", event=> {
    if (event.target.id === "cohort") setDataset();
    render();
});
byId("reset-filters").addEventListener("click", ()=> {
    byId("filters").reset();
    setDataset();
    render();
});

showCoverage();
setDataset();
render();
