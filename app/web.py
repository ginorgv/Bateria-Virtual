"""Dashboard web del BMS: telemetría en vivo por WebSocket y controles.

Sin dependencias externas: HTML + CSS + JS servidos desde FastAPI.
"""

DASHBOARD_HTML = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BMS Virtual</title>
<link rel="icon" href="data:,">
<style>
  :root { color-scheme: dark; --bg:#0f1115; --panel:#151a21; --line:#232833; --muted:#8b98a9; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:#e6e8eb; font:14px/1.5 system-ui,"Segoe UI",sans-serif; }
  header { padding:14px 24px; border-bottom:1px solid var(--line); display:flex; gap:12px;
           align-items:center; flex-wrap:wrap; }
  h1 { font-size:18px; margin:0; }
  .badge { padding:3px 10px; border-radius:999px; background:#1d2430; color:#9fb3c8;
           font-size:12px; white-space:nowrap; }
  .badge.state-fault { background:#3d1a1a; color:#f85149; font-weight:600; }
  .badge.state-charge { background:#12301c; color:#3fb950; }
  .badge.state-discharge { background:#2a2312; color:#d29922; }
  .badge.state-off { background:#231a1a; color:#ff7b72; }
  .badge.ok { color:#3fb950; } .badge.warn { color:#d29922; } .badge.bad { color:#f85149; }
  a.badge { text-decoration:none; }
  main { padding:20px 24px 40px; display:grid; gap:20px; max-width:1400px; margin:0 auto; }
  .cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(135px,1fr)); gap:10px; }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:10px 12px; }
  .card .k { font-size:11px; color:var(--muted); text-transform:uppercase; letter-spacing:.05em; }
  .card .v { font-size:20px; font-weight:600; margin-top:2px; font-variant-numeric:tabular-nums; }
  h2 { font-size:14px; color:#9fb3c8; margin:0 0 8px; text-transform:uppercase; letter-spacing:.05em; }
  .charts { display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:12px; }
  .chart { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:10px 12px; }
  .chart .head { display:flex; justify-content:space-between; font-size:12px; color:var(--muted); }
  .chart .head b { color:#e6e8eb; font-size:14px; }
  canvas { width:100%; height:80px; display:block; margin-top:6px; }
  .panel { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:12px 14px; }
  table { border-collapse:collapse; width:100%; font-variant-numeric:tabular-nums; }
  th, td { padding:5px 8px; border-bottom:1px solid #1c222c; text-align:right; }
  th:first-child, td:first-child { text-align:left; }
  th { color:var(--muted); font-weight:500; font-size:12px; }
  .bar { height:8px; background:#1e242e; border-radius:4px; overflow:hidden; min-width:70px; }
  .bar > i { display:block; height:100%; background:#3d8bfd; }
  .dot { width:8px; height:8px; border-radius:50%; display:inline-block; background:#3fb950; }
  .dot.off { background:#2a3140; }
  .chips { display:flex; gap:6px; flex-wrap:wrap; }
  .chip { padding:2px 8px; border-radius:999px; font-size:12px; background:#1d2430; color:#9fb3c8; }
  .chip.bad { background:#3d1a1a; color:#ff7b72; }
  .chip.warn { background:#2a2312; color:#d29922; }
  .chip.ok { background:#12301c; color:#3fb950; }
  .controls { display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:10px; align-items:end; }
  label { font-size:12px; color:var(--muted); display:flex; flex-direction:column; gap:4px; }
  input, select, button { font:inherit; background:#0d1117; color:#e6e8eb; border:1px solid #2b3442;
                          border-radius:8px; padding:7px 9px; }
  button { cursor:pointer; background:#1f6feb; border-color:#1f6feb; font-weight:600; }
  button.secondary { background:#1d2430; border-color:#2b3442; font-weight:500; }
  button:hover { filter:brightness(1.1); }
  #toast { font-size:12px; color:var(--muted); min-height:18px; }
  #toast.ok { color:#3fb950; } #toast.bad { color:#f85149; }
  details summary { cursor:pointer; color:var(--muted); font-size:12px; }
  pre { background:#0d1117; border:1px solid var(--line); border-radius:8px; padding:10px;
        overflow:auto; font-size:12px; max-height:320px; }
</style>
</head>
<body>
<header>
  <h1>BMS Virtual — LiFePO4 16S</h1>
  <span class="badge" id="state">conectando…</span>
  <span class="badge" id="pack">—</span>
  <span class="badge" id="contactor">contactor —</span>
  <span class="badge" id="link">sin conexión</span>
  <a class="badge" href="/docs">API</a>
</header>

<main>
  <section class="cards" id="cards"></section>

  <section>
    <h2>Tendencia (5 min)</h2>
    <div class="charts">
      <div class="chart">
        <div class="head"><span>Tensión pack</span><b id="ch-v">—</b></div>
        <canvas id="chart-v"></canvas>
      </div>
      <div class="chart">
        <div class="head"><span>Corriente</span><b id="ch-i">—</b></div>
        <canvas id="chart-i"></canvas>
      </div>
      <div class="chart">
        <div class="head"><span>SoC</span><b id="ch-soc">—</b></div>
        <canvas id="chart-soc"></canvas>
      </div>
    </div>
  </section>

  <section class="panel" id="cells-panel">
    <h2>Celdas</h2>
    <table>
      <thead><tr><th>#</th><th>V (mV)</th><th>T (°C)</th><th>Balanceo</th><th>Nivel</th></tr></thead>
      <tbody id="cells"></tbody>
    </table>
  </section>

  <section class="panel" id="alarms-panel">
    <h2>Alarmas y límites</h2>
    <div class="chips" id="alarms"></div>
    <div style="height:8px"></div>
    <div class="chips" id="reasons"></div>
  </section>

  <section class="panel" id="controls-panel">
    <h2>Controles</h2>
    <div class="controls">
      <label>Corriente (A, + carga / − descarga)
        <input id="in-current" type="number" step="5" value="0">
      </label>
      <button id="btn-current">Aplicar corriente</button>

      <label>Temperatura ambiente (°C)
        <input id="in-ambient" type="number" step="1" value="22">
      </label>
      <button id="btn-ambient" class="secondary">Aplicar ambiente</button>

      <label>Velocidad de simulación (×)
        <input id="in-speed" type="number" step="0.5" min="0.1" max="60" value="1">
      </label>
      <button id="btn-speed" class="secondary">Aplicar velocidad</button>

      <label>Token de API (si aplica)
        <input id="in-token" type="password" autocomplete="off" placeholder="X-API-Token">
      </label>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button id="btn-contactor" class="secondary">Abrir contactor</button>
        <button id="btn-reset" class="secondary">Reponer fallos</button>
      </div>

      <label>Fallo a inyectar
        <select id="in-fault"></select>
      </label>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button id="btn-fault" class="secondary">Inyectar fallo</button>
        <button id="btn-clear-faults" class="secondary">Limpiar fallos</button>
      </div>
    </div>
    <p id="toast"></p>
  </section>

  <section class="panel">
    <details>
      <summary>Snapshot JSON</summary>
      <pre id="raw">cargando…</pre>
    </details>
  </section>
</main>

<script>
const STATE_LABELS = {
  INIT: "Iniciando", STANDBY: "En espera", CHARGE: "Cargando",
  DISCHARGE: "Descargando", FAULT: "FALLO", OFF: "Contacto abierto",
};
const REASON_LABELS = {
  fault: "fallo activo", low_temp: "frío", high_temp: "calor",
  cell_ov: "celda alta", cell_uv: "celda baja", soc_high: "SoC alto", soc_low: "SoC bajo",
};
const MAX_POINTS = 600;

const history = { v: [], i: [], soc: [] };
let lastState = null;
let ws = null;
let retries = 0;
let pollTimer = null;

const $ = (id) => document.getElementById(id);
const fmt = (value, digits = 1) => Number(value).toFixed(digits);

function setLink(text, cls = "") {
  const el = $("link");
  el.textContent = text;
  el.className = "badge " + cls;
}

function toast(text, cls = "") {
  const el = $("toast");
  el.textContent = text;
  el.className = cls;
  if (text) setTimeout(() => { if (el.textContent === text) el.textContent = ""; }, 4000);
}

function card(label, value, cls = "") {
  return `<div class="card"><div class="k">${label}</div><div class="v ${cls}">${value}</div></div>`;
}

function drawChart(canvas, data, color) {
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth || 300;
  const height = canvas.clientHeight || 80;
  canvas.width = Math.round(width * dpr);
  canvas.height = Math.round(height * dpr);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  if (data.length < 2) return;

  let min = Math.min(...data);
  let max = Math.max(...data);
  const span = max - min;
  const pad = span < 1e-6 ? 0.5 : span * 0.12;
  min -= pad; max += pad;

  const x = (i) => (i / (data.length - 1)) * width;
  const y = (v) => height - ((v - min) / (max - min)) * (height - 8) - 4;

  ctx.strokeStyle = "#1e242e";
  ctx.lineWidth = 1;
  for (let g = 1; g < 4; g++) {
    const yy = (height / 4) * g;
    ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(width, yy); ctx.stroke();
  }

  const gradient = ctx.createLinearGradient(0, 0, 0, height);
  gradient.addColorStop(0, color + "66");
  gradient.addColorStop(1, color + "00");
  ctx.beginPath();
  ctx.moveTo(0, height);
  data.forEach((value, index) => ctx.lineTo(x(index), y(value)));
  ctx.lineTo(width, height);
  ctx.closePath();
  ctx.fillStyle = gradient;
  ctx.fill();

  ctx.beginPath();
  data.forEach((value, index) => {
    if (index === 0) ctx.moveTo(x(index), y(value));
    else ctx.lineTo(x(index), y(value));
  });
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.6;
  ctx.stroke();
}

function render(state) {
  lastState = state;
  const stateEl = $("state");
  stateEl.textContent = STATE_LABELS[state.state_name] || state.state_name;
  stateEl.className = "badge state-" + state.state_name.toLowerCase();
  $("pack").textContent =
    `${fmt(state.pack.voltage_v, 2)} V · ${fmt(state.pack.current_a, 1)} A · ${fmt(state.pack.power_w, 0)} W`;
  $("contactor").textContent = state.contactor_closed ? "contactor cerrado" : "contactor abierto";
  $("contactor").className = "badge " + (state.contactor_closed ? "ok" : "bad");

  const faulted = state.faults.names.length > 0;
  const warning = state.warnings.names.length > 0;
  $("cards").innerHTML =
    card("SoC", `${fmt(state.soc_pct, 1)} %`) +
    card("SoH", `${fmt(state.soh_pct, 1)} %`) +
    card("T máx", `${fmt(state.temperatures.max_c, 1)} °C`) +
    card("Δ celdas", `${fmt(state.cells.delta_mv, 0)} mV`) +
    card("CCL / DCL", `${fmt(state.limits.ccl_a, 0)} / ${fmt(state.limits.dcl_a, 0)} A`) +
    card("Ciclos", fmt(state.cycles, 1)) +
    card("Estado", STATE_LABELS[state.state_name] || state.state_name,
         faulted ? "bad" : warning ? "warn" : "ok");

  // Gráficas
  history.v.push(state.pack.voltage_v);
  history.i.push(state.pack.current_a);
  history.soc.push(state.soc_pct);
  for (const key of ["v", "i", "soc"]) {
    if (history[key].length > MAX_POINTS) history[key].shift();
  }
  drawChart($("chart-v"), history.v, "#3d8bfd");
  drawChart($("chart-i"), history.i, "#d29922");
  drawChart($("chart-soc"), history.soc, "#3fb950");
  $("ch-v").textContent = `${fmt(state.pack.voltage_v, 2)} V`;
  $("ch-i").textContent = `${fmt(state.pack.current_a, 1)} A`;
  $("ch-soc").textContent = `${fmt(state.soc_pct, 1)} %`;

  // Celdas
  $("cells").innerHTML = state.cells.voltages_v.map((voltage, index) => {
    const level = Math.max(0, Math.min(100, ((voltage - 2.8) / (3.45 - 2.8)) * 100));
    const temp = index < state.cells.temps_c.length ? `${fmt(state.cells.temps_c[index], 1)}` : "—";
    const balancing = state.cells.balancing[index] ? '<span class="dot"></span>' : '<span class="dot off"></span>';
    return `<tr><td>${index + 1}</td><td>${fmt(voltage * 1000, 1)}</td><td>${temp}</td>
      <td>${balancing}</td><td><div class="bar"><i style="width:${level}%"></i></div></td></tr>`;
  }).join("");

  // Alarmas
  const chips = [];
  state.faults.names.forEach((name) => chips.push(`<span class="chip bad">${name}</span>`));
  state.warnings.names.forEach((name) => chips.push(`<span class="chip warn">${name}</span>`));
  $("alarms").innerHTML = chips.length ? chips.join("") : '<span class="chip ok">sin alarmas</span>';

  const reasons = state.limits.reasons.map(
    (reason) => `<span class="chip warn">${REASON_LABELS[reason] || reason}</span>`
  );
  $("reasons").innerHTML = reasons.length
    ? `<span class="chip">derrateo:</span>${reasons.join("")}`
    : '<span class="chip ok">límites sin derrateo</span>';

  $("raw").textContent = JSON.stringify(state, null, 2);
  $("btn-contactor").textContent = state.contactor_closed ? "Abrir contactor" : "Cerrar contactor";
  $("in-ambient").value = fmt(state.control.ambient_c, 0);
}

async function api(path, body) {
  const headers = { "Content-Type": "application/json" };
  const token = $("in-token").value.trim();
  if (token) headers["X-API-Token"] = token;
  const response = await fetch("/api/v1" + path, {
    method: "POST", headers, body: JSON.stringify(body),
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail || `HTTP ${response.status}`);
  }
  return response.json();
}

async function action(path, body, okText) {
  try {
    const state = await api(path, body);
    toast(okText, "ok");
    render(state);
  } catch (error) {
    toast(String(error.message || error), "bad");
  }
}

async function actionOnly(path, body, okText) {
  try {
    await api(path, body);
    toast(okText, "ok");
  } catch (error) {
    toast(String(error.message || error), "bad");
  }
}

async function loadFaultCatalog() {
  try {
    const data = await (await fetch("/api/v1/faults")).json();
    $("in-fault").innerHTML = data.catalog
      .map((fault) => `<option value="${fault.key}">${fault.code}. ${fault.label}</option>`)
      .join("");
  } catch {
    $("in-fault").innerHTML = "<option>sin catálogo</option>";
  }
}

function startPolling() {
  if (pollTimer) return;
  pollTimer = setInterval(async () => {
    try {
      render(await (await fetch("/api/v1/state")).json());
      setLink("modo consulta", "warn");
    } catch { /* reintento automático */ }
  }, 2000);
}

function stopPolling() {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
}

function connect() {
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  const token = $("in-token").value.trim();
  const url = `${protocol}://${location.host}/api/v1/ws${token ? "?token=" + encodeURIComponent(token) : ""}`;
  setLink("conectando…", "warn");
  ws = new WebSocket(url);
  ws.onopen = () => { retries = 0; stopPolling(); setLink("en vivo", "ok"); };
  ws.onmessage = (event) => {
    try { render(JSON.parse(event.data)); } catch (error) { console.error(error); }
  };
  ws.onclose = () => {
    setLink("reconectando…", "warn");
    retries = Math.min(retries + 1, 6);
    if (retries >= 3) startPolling();
    setTimeout(connect, Math.min(10000, 400 * 2 ** retries));
  };
  ws.onerror = () => { try { ws.close(); } catch { /* ya cerrado */ } };
}

$("btn-current").onclick = () =>
  action("/control/current", { current_a: Number($("in-current").value) }, "corriente aplicada");
$("btn-ambient").onclick = () =>
  action("/control/ambient", { ambient_c: Number($("in-ambient").value) }, "ambiente aplicado");
$("btn-speed").onclick = () =>
  action("/control/speed", { factor: Number($("in-speed").value) }, "velocidad aplicada");
$("btn-reset").onclick = () => action("/reset", {}, "fallos repuestos");
$("btn-contactor").onclick = () =>
  action("/control/contactor", { closed: !(lastState && lastState.contactor_closed) }, "contactor actualizado");
$("btn-fault").onclick = () =>
  actionOnly("/faults/inject", { code: $("in-fault").value }, "fallo inyectado");
$("btn-clear-faults").onclick = () => actionOnly("/faults/clear", {}, "fallos limpiados");
loadFaultCatalog();

$("in-token").value = sessionStorage.getItem("bms-token") || "";
$("in-token").onchange = () => {
  sessionStorage.setItem("bms-token", $("in-token").value.trim());
  if (ws) ws.close();
};

window.addEventListener("resize", () => {
  drawChart($("chart-v"), history.v, "#3d8bfd");
  drawChart($("chart-i"), history.i, "#d29922");
  drawChart($("chart-soc"), history.soc, "#3fb950");
});

connect();
</script>
</body>
</html>
"""
