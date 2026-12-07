# ND-SCALPING V7 - app.py
# Flask + dashboard. Start command no Render: python app.py
# Ficheiros: app.py (rotas + pagina), trading.py (regras do grid), exchange_management.py (Bybit),
#            config.py (estado e ajustes), requirements.txt
import os
import threading

from flask import Flask, Response, jsonify, request

from config import effective_mode, mode_warning, normalize_settings, state, state_lock
from exchange_management import diagnostico
from trading import conta_loop, engine_loop, iniciar_robo, parar_robo, public_state

app = Flask(__name__)


@app.route("/")
def index():
    return Response(PAGE, mimetype="text/html")


@app.route("/api/state")
def api_state():
    r = jsonify(public_state())
    r.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return r


@app.route("/api/start", methods=["POST"])
def api_start():
    ok, message, code = iniciar_robo()
    return jsonify({"ok": ok, "message": message, "bybit_error": state["bybit_error"]}), code


@app.route("/api/diagnostico", methods=["POST"])
def api_diagnostico():
    return jsonify({"passos": diagnostico()})


@app.route("/api/stop", methods=["POST"])
def api_stop():
    parar_robo()
    return jsonify({"ok": True, "message": "Parado."})


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        with state_lock:
            antigo = state["settings"]["mode"]
            merged = dict(state["settings"])
            merged.update(data)
            state["settings"] = normalize_settings(merged)
            novo = state["settings"]["mode"]
            if state["running"] and novo != antigo:
                state["running"] = False
                state["closing_only"] = False
                state["message"] = "Modo mudou de " + antigo + " para " + novo + ": robo parado. Carrega INICIAR para recomecar."
    return jsonify({"ok": True, "settings": state["settings"], "saved_mode": state["settings"]["mode"],
                    "effective_mode": effective_mode(), "mode_warning": mode_warning()})


PAGE = r"""
<!doctype html>
<html lang="pt">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ND-SCALPING V7</title>
<style>
  :root {
    --bg:#0b0d10; --panel:#10131a; --panel2:#0e1116; --line:#1d232e;
    --txt:#e8ecf1; --muted:#8b95a5; --muted2:#5c6673;
    --green:#22c55e; --red:#ef4444; --amber:#fbbf24;
  }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--txt);
         font-family:"Inter","Segoe UI",system-ui,-apple-system,Arial,sans-serif;
         -webkit-font-smoothing:antialiased; }
  /* ---------- topo ---------- */
  header { display:flex; justify-content:space-between; align-items:center; gap:12px;
           padding:14px 20px; border-bottom:1px solid var(--line); background:var(--bg);
           position:sticky; top:0; z-index:10; flex-wrap:wrap; }
  .brand { font-size:17px; font-weight:800; letter-spacing:.14em; color:var(--txt); }
  .brand span { color:var(--green); }
  .pills { display:flex; gap:8px; flex-wrap:wrap; }
  .pill { border:1px solid var(--line); border-radius:999px; padding:5px 12px;
          font-size:11.5px; font-weight:700; color:var(--muted); background:var(--panel); letter-spacing:.04em; }
  .pill b { color:var(--txt); font-weight:700; }
  /* ---------- faixa de info ---------- */
  .topbar { display:flex; gap:0; padding:0 20px; border-bottom:1px solid var(--line);
            background:var(--panel2); overflow-x:auto; }
  .stat { padding:12px 22px 12px 0; margin-right:22px; border-right:1px solid var(--line); min-width:110px; }
  .stat:last-child { border-right:0; }
  .stat .k { font-size:10.5px; font-weight:700; letter-spacing:.1em; text-transform:uppercase; color:var(--muted2); }
  .stat .v { font-size:16px; font-weight:700; margin-top:3px; color:var(--txt); white-space:nowrap; }
  .stat .v small { font-size:11px; font-weight:600; color:var(--muted); }
  .positive { color:var(--green)!important; } .negative { color:var(--red)!important; }
  /* ---------- corpo ---------- */
  main { max-width:1180px; margin:0 auto; padding:18px 20px 120px; }
  .message { background:var(--panel); border:1px solid var(--line); padding:11px 14px;
             border-radius:12px; margin-bottom:12px; font-size:13px; color:var(--muted);
             display:flex; justify-content:space-between; gap:10px; flex-wrap:wrap; }
  .message b { color:var(--txt); font-weight:600; }
  .warn { border:1px solid #4a3b12; background:#1c1607; color:var(--amber);
          padding:10px 14px; border-radius:12px; margin-bottom:12px; font-size:12.5px; font-weight:600; }
  .warn:empty { display:none; }
  /* ---------- tabs ---------- */
  .tabs { position:fixed; left:0; right:0; bottom:0; display:flex; gap:6px;
          padding:10px 12px calc(10px + env(safe-area-inset-bottom));
          background:rgba(11,13,16,.92); backdrop-filter:blur(10px);
          border-top:1px solid var(--line); z-index:20; }
  .tab { border:1px solid var(--line); background:var(--panel); color:var(--muted);
         padding:12px 10px; border-radius:11px; cursor:pointer; font-weight:700; flex:1; font-size:13px;
         letter-spacing:.03em; transition:all .15s; }
  .tab.active { background:var(--green); color:#04120a; border-color:var(--green); }
  .panel { display:none; } .panel.active { display:block; }
  /* ---------- cartoes ---------- */
  .grid { display:grid; grid-template-columns:repeat(3,1fr); gap:12px; }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:16px 18px;
          transition:border-color .15s; }
  .card:hover { border-color:#2a3342; }
  .label { color:var(--muted2); font-size:11px; font-weight:700; letter-spacing:.09em; text-transform:uppercase; }
  .big { font-size:26px; font-weight:750; margin-top:6px; font-variant-numeric:tabular-nums; }
  .sub { color:var(--muted); font-size:11.5px; margin-top:4px; }
  h2 { font-size:12px; font-weight:800; letter-spacing:.14em; text-transform:uppercase;
       color:var(--muted2); margin:26px 0 10px; }
  /* ---------- botoes ---------- */
  button { border:0; border-radius:12px; padding:13px 18px; font-weight:800; cursor:pointer; font-family:inherit; }
  .bigbtn { width:100%; min-height:64px; font-size:19px; letter-spacing:.08em; }
  .start { background:var(--green); color:#04120a; }
  .stop { background:var(--red); color:#fff; }
  .save { background:var(--green); color:#04120a; width:100%; min-height:50px; font-size:15px; }
  .actions { margin:4px 0 18px; }
  /* ---------- listas ---------- */
  .order { display:flex; justify-content:space-between; align-items:center; gap:10px;
           padding:11px 2px; border-bottom:1px solid var(--line); font-size:13.5px; }
  .order:last-child { border-bottom:0; }
  .order .tag { font-weight:800; font-size:11px; letter-spacing:.06em; padding:3px 9px; border-radius:6px; }
  .tag.LONG { background:rgba(34,197,94,.12); color:var(--green); }
  .tag.SHORT { background:rgba(239,68,68,.12); color:var(--red); }
  .tag.PENDING { background:rgba(139,149,165,.12); color:var(--muted); }
  .tag.ACTIVE { background:rgba(251,191,36,.12); color:var(--amber); }
  .order .nums { color:var(--muted); font-size:12.5px; font-variant-numeric:tabular-nums; }
  .order .profit { font-weight:700; font-size:13.5px; white-space:nowrap; font-variant-numeric:tabular-nums; }
  .refbar { background:rgba(251,191,36,.1); border:1px dashed rgba(251,191,36,.45); color:var(--amber);
            border-radius:10px; padding:8px 12px; font-weight:700; font-size:12px; letter-spacing:.05em;
            display:flex; justify-content:space-between; gap:10px; margin:6px 0; }
  .histrow { padding:11px 2px; border-bottom:1px solid var(--line); font-size:13px; }
  .histrow:last-child { border-bottom:0; }
  .histrow small { color:var(--muted); font-size:11.5px; }
  /* ---------- mercado ---------- */
  canvas { width:100%; height:340px; background:var(--panel2); border:1px solid var(--line); border-radius:14px; }
  .market { display:grid; grid-template-columns:1fr 1fr; gap:14px; margin-top:14px; }
  .market h3 { margin:0 0 6px; font-size:12px; letter-spacing:.12em; text-transform:uppercase; }
  .m-long h3 { color:var(--green); } .m-short h3 { color:var(--red); }
  /* ---------- ajustes ---------- */
  .field { display:grid; gap:6px; margin-bottom:14px; }
  .field label { font-size:12px; font-weight:700; color:var(--muted); letter-spacing:.04em; }
  .field .hint { font-size:11px; color:var(--muted2); }
  input, select { padding:12px; border:1px solid var(--line); border-radius:10px; font-size:15px; width:100%;
                  background:var(--panel2); color:var(--txt); font-family:inherit; }
  input:focus, select:focus { outline:none; border-color:var(--green); }
  @media (max-width:700px) { .grid { grid-template-columns:1fr 1fr; } .market { grid-template-columns:1fr; }
                             .big { font-size:21px; } .stat { min-width:90px; padding:10px 14px 10px 0; margin-right:14px; } }
  @media (max-width:460px) { .grid { grid-template-columns:1fr; } }
</style>
</head>
<body>
<header>
  <div class="brand">ND-<span>SCALPING</span> <small style="color:var(--muted2);font-size:11px;letter-spacing:.05em;">V7</small></div>
  <div class="pills">
    <span class="pill">Modo <b id="pillMode">PAPEL</b></span>
    <span class="pill">Exchange <b>Bybit</b></span>
    <span class="pill"><b>BTC</b> Perp</span>
  </div>
</header>

<div class="topbar" id="statusLine"></div>

<main>
  <div class="warn" id="modeWarning"></div>
  <div class="warn" id="bybitError"></div>
  <div class="warn" id="contaError"></div>
  <div class="message"><span id="message">Pronto.</span><span id="clockNote" style="color:var(--muted2)"></span></div>

  <div class="tabs">
    <button class="tab active" data-tab="dashboard">Dashboard</button>
    <button class="tab" data-tab="mercado">Mercado</button>
    <button class="tab" data-tab="historico">Historico</button>
    <button class="tab" data-tab="ajustes">Ajustes</button>
  </div>

  <section class="panel active" id="panel-dashboard">
    <div class="actions"><button class="bigbtn start" id="mainBtn" onclick="toggleBot()">INICIAR BOT</button></div>
    <div class="grid">
      <div class="card"><div class="label">Saldo</div><div class="big" id="balance">--</div><div class="sub" id="balanceNote"></div></div>
      <div class="card"><div class="label">Lucro total</div><div class="big" id="totalProfit">--</div><div class="sub">obtido + vivo</div></div>
      <div class="card"><div class="label">Preco vivo</div><div class="big" id="livePrice">--</div><div class="sub" id="priceSource"></div></div>
      <div class="card"><div class="label">Lucro obtido</div><div class="big" id="realized">--</div><div class="sub">ordens ja fechadas</div></div>
      <div class="card"><div class="label">Lucro vivo</div><div class="big" id="liveProfit">--</div><div class="sub">ativas agora, ja com taxa de fecho</div></div>
      <div class="card"><div class="label">Sessao</div><div class="big" id="modeLabel" style="font-size:18px;">PAPEL</div><div class="sub" id="savedModeLabel"></div></div>
    </div>
    <h2>Abertas</h2>
    <div class="card" id="openList">Sem ordens ACTIVE.</div>
  </section>

  <section class="panel" id="panel-mercado">
    <canvas id="chart" width="1100" height="340"></canvas>
    <h2>Grid</h2>
    <div class="card" id="gridList">Sem ordens. Carrega INICIAR BOT.</div>
    <div class="market">
      <div class="card m-long"><h3>&#9650; LONG</h3><div id="longList"></div></div>
      <div class="card m-short"><h3>&#9660; SHORT</h3><div id="shortList"></div></div>
    </div>
  </section>

  <section class="panel" id="panel-historico">
    <div class="card">
      <div class="field"><label>Filtrar por dia</label><input type="date" id="filterDay"></div>
      <div class="field"><label>Filtrar por mes</label><input type="month" id="filterMonth"></div>
      <div id="historyTotals" class="sub" style="margin-bottom:10px;"></div>
      <div id="historyRows"></div>
    </div>
  </section>

  <section class="panel" id="panel-ajustes">
    <div class="card">
      <div class="field"><label>Passo (USDT)</label><input id="setStep" type="number" step="any"><div class="hint">Distancia entre abertura e alvo de cada ordem.</div></div>
      <div class="field"><label>Intervalo de reentrada (USDT, 0 = automatico)</label><input id="setGap" type="number" step="any"><div class="hint" id="gapHint">Automatico = 40% do passo. E a distancia minima entre o fecho de uma ativa e a ativacao da seguinte, para nao ativar varias ao mesmo tempo.</div></div>
      <div class="field"><label>Qtd por lado</label><input id="setCount" type="number" step="1" min="1"></div>
      <div class="field"><label>Qty (BTC)</label><input id="setQty" type="number" step="any"></div>
      <div class="field"><label>Lucro meta (USDT)</label><input id="setTarget" type="number" step="any"></div>
      <div class="field"><label>Leverage</label><input id="setLeverage" type="number" step="1"></div>
      <div class="field"><label>Modo</label><select id="setMode"><option value="PAPEL">PAPEL</option><option value="REAL">REAL</option><option value="TESTE">TESTE</option></select></div>
      <div class="sub" id="saveResult" style="margin-bottom:10px;"></div>
      <button class="save" onclick="saveSettings()">Guardar Ajustes</button>
      <button class="save" style="margin-top:10px;background:var(--panel);color:var(--txt);border:1px solid var(--line);" onclick="testBybit()">Testar ligacao Bybit</button>
      <div id="diagResult" class="sub" style="margin-top:12px"></div>
    </div>
  </section>
</main>
<script>
let current = null;
function money(v) { return Number(v || 0).toFixed(4) + " USDT"; }
function fmt(v) { return Number(v || 0).toFixed(2); }
function profitClass(v) { return Number(v) < 0 ? "negative" : "positive"; }
function showTab(name) {
  document.querySelectorAll(".tab").forEach(function(b) { b.classList.toggle("active", b.dataset.tab === name); });
  document.querySelectorAll(".panel").forEach(function(p) { p.classList.toggle("active", p.id === "panel-" + name); });
  if (name === "mercado") drawChart();
}
document.querySelectorAll(".tab").forEach(function(b) { b.addEventListener("click", function() { showTab(b.dataset.tab); }); });
async function loadState() {
  try {
    const r = await fetch("/api/state", { cache: "no-store" });
    current = await r.json();
    render();
  } catch (e) {}
}
function render() {
  if (!current) return;
  current.price = current.preco_atual != null ? current.preco_atual : current.price;
  var estado = current.running ? (current.closing_only ? "A FECHAR SO" : "A OPERAR") : "PARADO";
  document.getElementById("statusLine").innerHTML =
    "<div class=stat><div class=k>Preco</div><div class=v>" + fmt(current.price) + " <small>USD</small></div></div>" +
    "<div class=stat><div class=k>Saldo</div><div class=v>" + (current.balance === null ? "--" : money(current.balance)) + "</div></div>" +
    "<div class=stat><div class=k>P&amp;L vivo</div><div class='v " + profitClass(current.live_profit) + "'>" + money(current.live_profit) + "</div></div>" +
    "<div class=stat><div class=k>Lucro total</div><div class='v " + profitClass(current.total_profit) + "'>" + money(current.total_profit) + "</div></div>" +
    "<div class=stat><div class=k>Estado</div><div class=v>" + estado + "</div></div>" +
    "<div class=stat><div class=k>Intervalo</div><div class=v>" + fmt(current.gap) + " <small>USDT</small></div></div>" +
    "<div class=stat><div class=k>Atualizado</div><div class=v>" + (current.last_price_at || "--") + " <small>" + (current.price_source || "") + "</small></div></div>";
  document.getElementById("clockNote").textContent = "Hora: " + (current.last_price_at || "--") + " | Fonte: " + (current.price_source || "--");
  document.getElementById("message").innerHTML = "<b>" + (current.message || "") + "</b>";
  document.getElementById("pillMode").textContent = current.effective_mode || current.settings.mode;
  var btn = document.getElementById("mainBtn");
  if (btn) { btn.textContent = current.running ? "PARAR ROBO" : "INICIAR BOT"; btn.className = "bigbtn " + (current.running ? "stop" : "start"); }
  document.getElementById("balance").textContent = current.balance === null ? "--" : money(current.balance);
  document.getElementById("balance").className = "big " + (Number(current.balance) < 0 ? "negative" : "");
  document.getElementById("balanceNote").textContent = current.effective_mode === "REAL" ? "carteira Bybit (USDT)" : Number(current.settings.initial_paper_balance).toFixed(0) + " + lucro - taxas de abertura (" + fmt(current.taxas_abertura_pagas) + ")";
  document.getElementById("totalProfit").textContent = money(current.total_profit);
  document.getElementById("totalProfit").className = "big " + (Number(current.total_profit) < 0 ? "negative" : "positive");
  document.getElementById("livePrice").textContent = current.price ? Number(current.price).toFixed(2) : "--";
  document.getElementById("priceSource").textContent = "fonte: " + (current.price_source || "--");
  document.getElementById("realized").textContent = money(current.realized_profit);
  document.getElementById("realized").className = "big " + profitClass(current.realized_profit);
  document.getElementById("liveProfit").textContent = money(current.live_profit);
  document.getElementById("liveProfit").className = "big " + profitClass(current.live_profit);
  document.getElementById("modeLabel").textContent = (current.effective_mode || current.settings.mode) + (current.closing_only ? " · FECHAR SO" : "");
  document.getElementById("savedModeLabel").textContent = "guardado: " + (current.saved_mode || current.settings.mode);
  document.getElementById("modeWarning").textContent = current.mode_warning || "";
  document.getElementById("contaError").textContent = current.conta_error ? ("Conta Bybit: " + current.conta_error) : "";
  document.getElementById("bybitError").textContent = current.bybit_error ? ("Sem leitura Bybit: " + current.bybit_error) : "";
  document.getElementById("openList").innerHTML = current.open.length ? current.open.map(function(o) {
    return orderRow(o);
  }).join("") : "Sem ordens ACTIVE.";
  renderGrid();
  document.getElementById("longList").innerHTML = listSide("LONG");
  document.getElementById("shortList").innerHTML = listSide("SHORT");
  fillSettings();
  renderHistory();
  drawChart();
}
function netLive(o) {
  if (o.status !== "ACTIVE" || o.entry === null || !current) return 0;
  var p = Number(current.price || 0);
  var gross = o.side === "LONG" ? (p - Number(o.entry)) * Number(o.qty) : (Number(o.entry) - p) * Number(o.qty);
  var taxaFechamento = Math.abs(p) * Number(o.qty) * Number(current.taker_fee || 0.00055);
  return gross - taxaFechamento;
}
function orderRow(o) {
  var base = o.status === "ACTIVE" ? Number(o.entry) : Number(o.price);
  var target = o.side === "LONG" ? base + Number(current.settings.step) : base - Number(current.settings.step);
  var profit = o.status === "ACTIVE" ? netLive(o) : 0;
  return "<div class=order><span><span class='tag " + o.side + "'>" + o.side + "</span> <span class='tag " + o.status + "' style='margin-left:6px;'>" + o.status + "</span></span>" +
    "<span class=nums>" + fmt(base) + " &#8594; " + fmt(target) + "</span>" +
    "<span class='profit " + profitClass(profit) + "'>" + (o.status === "ACTIVE" ? money(profit) : "&#183;") + "</span></div>";
}
function renderGrid() {
  var el = document.getElementById("gridList");
  if (!el) return;
  if (!current.orders.length) { el.textContent = "Sem ordens. Carrega INICIAR BOT."; return; }
  var rows = current.orders.slice().sort(function(a, b) { return Number(b.price) - Number(a.price); });
  var html = "";
  var refInserted = false;
  var price = Number(current.price || 0);
  rows.forEach(function(o) {
    if (!refInserted && price >= Number(o.price)) { html += "<div class=refbar><span>&#9679; PRECO ATUAL</span><span>" + fmt(price) + "</span></div>"; refInserted = true; }
    html += orderRow(o);
  });
  if (!refInserted) html += "<div class=refbar><span>&#9679; PRECO ATUAL</span><span>" + fmt(price) + "</span></div>";
  el.innerHTML = html;
}
function listSide(side) {
  const rows = current.orders.filter(function(o) { return o.side === side; });
  if (!rows.length) return "Sem ordens.";
  rows.sort(function(a, b) { return Number(b.price) - Number(a.price); });
  return rows.map(function(o) { return orderRow(o); }).join("");
}
function fillSettings() {
  const s = current.settings;
  if (document.activeElement && (document.activeElement.tagName === "INPUT" || document.activeElement.tagName === "SELECT")) return;
  document.getElementById("setStep").value = s.step;
  document.getElementById("setGap").value = s.gap;
  document.getElementById("setCount").value = s.orders_per_side;
  document.getElementById("setQty").value = s.qty;
  document.getElementById("setTarget").value = s.target_profit;
  document.getElementById("setLeverage").value = s.leverage;
  document.getElementById("setMode").value = current.saved_mode || s.mode;
  var gh = document.getElementById("gapHint");
  if (gh) gh.textContent = (Number(s.gap) > 0 ? "Manual: " + Number(s.gap) + " USDT." : "Automatico = 40% do passo = " + fmt(current.gap) + " USDT.") +
    " Distancia minima entre o fecho de uma ativa e a ativacao da seguinte: evita varias ativacoes em simultaneo na mesma direcao.";
}
async function saveSettings() {
  const body = { step: document.getElementById("setStep").value, gap: document.getElementById("setGap").value,
    orders_per_side: document.getElementById("setCount").value, qty: document.getElementById("setQty").value,
    target_profit: document.getElementById("setTarget").value, leverage: document.getElementById("setLeverage").value,
    mode: document.getElementById("setMode").value };
  const r = await fetch("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  try { await r.json(); } catch (e) {}
  const el = document.getElementById("saveResult");
  if (el) el.textContent = "Guardado.";
  await loadState();
}
async function testBybit() {
  const el = document.getElementById("diagResult");
  el.textContent = "A testar...";
  try {
    const r = await fetch("/api/diagnostico", { method: "POST" });
    const d = await r.json();
    el.textContent = "";
    d.passos.forEach(function(p) {
      const row = document.createElement("div");
      row.style.margin = "7px 0";
      row.style.color = p.ok ? "#22c55e" : "#ef4444";
      row.style.fontSize = "12.5px";
      row.textContent = (p.ok ? "OK  " : "ERRO  ") + p.passo + ": " + p.detalhe;
      el.appendChild(row);
    });
  } catch (e) { el.textContent = "Erro ao testar: " + e; }
}
async function startBot() { const r = await fetch("/api/start", { method: "POST" }); if (!r.ok) { try { const d = await r.json(); document.getElementById("message").innerHTML = "<b>" + (d.message || "Sem preco da Bybit.") + "</b>"; } catch (e) {} } await loadState(); }
async function stopBot() { await fetch("/api/stop", { method: "POST" }); await loadState(); }
async function toggleBot() { if (current && current.running) { await stopBot(); } else { await startBot(); } }
function renderHistory() {
  const day = document.getElementById("filterDay").value;
  const month = document.getElementById("filterMonth").value;
  const rows = current.history.filter(function(h) {
    if (day && !String(h.closed_at).startsWith(day)) return false;
    if (month && !String(h.closed_at).startsWith(month)) return false;
    return true;
  });
  let longTotal = 0, shortTotal = 0;
  rows.forEach(function(h) { if (h.side === "LONG") longTotal += Number(h.profit); else shortTotal += Number(h.profit); });
  const total = longTotal + shortTotal;
  const base = Number(current.settings.initial_paper_balance) || 1;
  const allTotal = current.history.reduce(function(s, h) { return s + Number(h.profit); }, 0);
  document.getElementById("historyTotals").innerHTML = "LONG: " + money(longTotal) + " &nbsp;|&nbsp; SHORT: " + money(shortTotal) + " &nbsp;|&nbsp; Total: " + money(total) + " (" + (total / base * 100).toFixed(2) + "%) &nbsp;|&nbsp; Sem filtro (= obtido): <b style='color:var(--txt)'>" + money(allTotal) + "</b>";
  document.getElementById("historyRows").innerHTML = rows.length ? rows.map(function(h) {
    var hora = String(h.closed_at || "").slice(11) || String(h.closed_at || "");
    return "<div class=histrow><div><span class='tag " + h.side + "'>" + h.side + "</span> &nbsp;" + hora + " &middot; <span class='" + profitClass(h.profit) + "' style='font-weight:700'>" + money(h.profit) + "</span> &middot; <small>" + (h.reason || "") + "</small></div><div><small>" + fmt(h.entry) + " &#8594; " + fmt(h.exit) + " &middot; alvo " + (h.target === null ? "--" : fmt(h.target)) + " / trava " + (h.trailing === null ? "--" : fmt(h.trailing)) + "</small></div></div>";
  }).join("") : "Sem historico.";
}
document.getElementById("filterDay").addEventListener("change", renderHistory);
document.getElementById("filterMonth").addEventListener("change", renderHistory);
function drawChart() {
  const canvas = document.getElementById("chart");
  if (!canvas || !current) return;
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const points = current.price_history.map(function(p) { return p.price; });
  ctx.fillStyle = "#8b95a5";
  ctx.font = "12px Inter, Arial";
  if (points.length < 2) { ctx.fillText("A aguardar preco vivo...", 20, 40); return; }
  let min = Math.min.apply(null, points);
  let max = Math.max.apply(null, points);
  const pad = Math.max((max - min) * 0.2, Number(current.settings.step) || 1);
  min -= pad; max += pad;
  const labels = [];
  current.orders.forEach(function(o) { labels.push({ price: o.price, text: o.side + " " + Number(o.price).toFixed(0) }); });
  labels.sort(function(a, b) { return b.price - a.price; });
  const y = function(p) { return 20 + (max - p) / (max - min) * 290; };
  ctx.strokeStyle = "#1d232e";
  let lastLabelY = -999;
  labels.forEach(function(item) {
    const yy = y(item.price);
    ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(canvas.width, yy); ctx.stroke();
    if (Math.abs(yy - lastLabelY) >= 18) { ctx.fillStyle = o_color(item.text); ctx.fillText(item.text, 10, yy - 5); lastLabelY = yy; }
  });
  function o_color(t) { return t.indexOf("LONG") === 0 ? "#22c55e" : "#ef4444"; }
  const py = y(Number(current.price || 0));
  ctx.strokeStyle = "#fbbf24"; ctx.setLineDash([5, 5]);
  ctx.beginPath(); ctx.moveTo(0, py); ctx.lineTo(canvas.width, py); ctx.stroke();
  ctx.setLineDash([]);
  ctx.fillStyle = "#fbbf24"; ctx.fillText("preco " + Number(current.price || 0).toFixed(1), canvas.width - 120, py - 6);
  ctx.strokeStyle = "#22c55e"; ctx.lineWidth = 2; ctx.beginPath();
  points.forEach(function(p, i) { const x = i / Math.max(points.length - 1, 1) * canvas.width; if (i === 0) ctx.moveTo(x, y(p)); else ctx.lineTo(x, y(p)); });
  ctx.stroke();
}
setInterval(loadState, 500);
loadState();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    threading.Thread(target=engine_loop, daemon=True).start()
    threading.Thread(target=conta_loop, daemon=True).start()
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
