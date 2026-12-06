# ND-SCALPING V6 - app.py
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
    # So leitura: nao altera nada na conta. Mostra passo a passo onde a ligacao falha.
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
                # Nunca muda de modo a meio: as ordens do grid pertencem ao modo em que comecou.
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
<title>ND-SCALPING V6</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; background: #0a0a0a; color: #fff; font-family: Arial, sans-serif; }
  header { background: #0a0a0a; border-bottom: 1px solid #262626; padding: 16px 18px 12px; display: flex; justify-content: space-between; gap: 12px; align-items: center; flex-wrap: wrap; position: sticky; top: 0; z-index: 10; }
  h1 { margin: 0; font-size: 26px; color: #00e676; letter-spacing: .02em; }
  .pills { display: flex; gap: 8px; flex-wrap: wrap; }
  .pill { border: 1px solid #333; border-radius: 999px; padding: 7px 12px; font-size: 13px; font-weight: 800; color: #e5e5e5; background: #141414; }
  .status { display: flex; gap: 18px; flex-wrap: wrap; padding: 12px 18px; border-bottom: 1px solid #262626; font-size: 14px; color: #cfcfcf; background: #0a0a0a; }
  .status b { color: #fff; }
  .status .live { font-weight: 800; }
  main { max-width: 1180px; margin: 0 auto; padding: 16px 18px 110px; }
  .tabs { position: fixed; left: 0; right: 0; bottom: 0; display: flex; gap: 6px; padding: 10px 12px calc(10px + env(safe-area-inset-bottom)); background: #0a0a0a; border-top: 1px solid #262626; z-index: 20; }
  .tab { border: 1px solid #2a2a2a; background: #141414; color: #cfcfcf; padding: 13px 10px; border-radius: 12px; cursor: pointer; font-weight: 800; flex: 1; font-size: 14px; }
  .tab.active { background: #00e676; color: #000; border-color: #00e676; }
  .panel { display: none; }
  .panel.active { display: block; }
  .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }
  .card { background: #141414; border: 1px solid #262626; border-radius: 16px; padding: 16px; }
  .warning { background: #2a2100; border: 1px solid #f2d49b; color: #ffe08a; padding: 10px 14px; border-radius: 12px; margin-bottom: 14px; font-weight: 700; }
  .warning:empty { display: none; }
  .label { color: #a8adb4; font-size: 13px; }
  .big { font-size: 30px; font-weight: 800; margin-top: 6px; overflow-wrap: anywhere; }
  .positive { color: #00e676; }
  .negative { color: #ff5252; }
  .actions { display: flex; gap: 10px; margin: 16px 0; }
  button { border: 0; border-radius: 12px; padding: 13px 18px; font-weight: 800; cursor: pointer; }
  .bigbtn { width: 100%; min-height: 72px; font-size: 22px; letter-spacing: .06em; }
  .start { background: #00e676; color: #000; }
  .stop { background: #ff1744; color: #fff; }
  .save { background: #00e676; color: #000; width: 100%; min-height: 54px; font-size: 17px; }
  canvas { width: 100%; height: 380px; background: #0f0f0f; border: 1px solid #262626; border-radius: 16px; }
  .market { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 14px; }
  .market h2 { margin-top: 0; }
  .short h2 { color: #ff5252; }
  .long h2 { color: #00e676; }
  .order { display: flex; justify-content: space-between; gap: 10px; padding: 12px 0; border-bottom: 1px solid #262626; overflow-wrap: anywhere; }
  .order small { color: #a8adb4; }
  .order .profit { font-weight: 800; white-space: nowrap; }
  .refbar { background: #ffd600; color: #000; border-radius: 10px; padding: 10px 12px; font-weight: 900; display: flex; justify-content: space-between; gap: 10px; margin: 6px 0; overflow-wrap: anywhere; }
  .histrow { padding: 12px 0; border-bottom: 1px solid #262626; overflow-wrap: anywhere; }
  .histrow small { color: #a8adb4; }
  .field { display: grid; gap: 6px; margin-bottom: 12px; }
  .field label { font-weight: 700; }
  input, select { padding: 12px; border: 1px solid #333; border-radius: 10px; font-size: 16px; width: 100%; background: #0a0a0a; color: #fff; }
  .message { background: #141414; border: 1px solid #262626; padding: 12px 14px; border-radius: 12px; margin-bottom: 14px; color: #e5e5e5; overflow-wrap: anywhere; }
  @media (max-width: 700px) { .grid { grid-template-columns: 1fr; } .market { grid-template-columns: 1fr; } .big { font-size: 26px; } }
</style>
</head>
<body>
<header><h1>ND-SCALPING</h1><div class="pills"><span class="pill" id="pillMode">Modo: PAPEL</span><span class="pill">Exchange: Bybit</span><span class="pill">BTC</span></div></header>
<div class="status" id="statusLine">A ligar ao preco vivo...</div>
<main>
  <div class="message" id="message">Pronto.</div>
  <div class="warning" id="modeWarning"></div>
  <div class="warning" id="bybitError"></div>
  <div class="warning" id="contaError"></div>
  <div class="tabs">
    <button class="tab active" data-tab="dashboard">Dashboard</button>
    <button class="tab" data-tab="mercado">Mercado</button>
    <button class="tab" data-tab="historico">Historico</button>
    <button class="tab" data-tab="ajustes">Ajustes</button>
  </div>
  <section class="panel active" id="panel-dashboard">
    <div class="actions"><button class="bigbtn start" id="mainBtn" onclick="toggleBot()">INICIAR BOT</button></div>
    <div class="grid">
      <div class="card"><div class="label">Saldo</div><div class="big" id="balance">--</div><div class="label" id="balanceNote"></div></div>
      <div class="card"><div class="label">Lucro total</div><div class="big" id="totalProfit">--</div></div>
      <div class="card"><div class="label">Preco vivo</div><div class="big" id="livePrice">--</div><div class="label" id="priceSource"></div></div>
      <div class="card"><div class="label">Lucro obtido</div><div class="big" id="realized">--</div></div>
      <div class="card"><div class="label">Lucro vivo</div><div class="big" id="liveProfit">--</div></div>
      <div class="card"><div class="label">Modo</div><div class="big" id="modeLabel">PAPEL</div><div class="label" id="savedModeLabel"></div></div>
    </div>
    <h2>GRID</h2>
    <div class="card" id="gridList">Sem ordens. Carrega INICIAR BOT.</div>
    <h2>Abertas</h2>
    <div class="card" id="openList">Sem ordens ACTIVE.</div>
  </section>
  <section class="panel" id="panel-mercado">
    <canvas id="chart" width="1100" height="380"></canvas>
    <div class="market">
      <div class="card short"><h2>SHORT &#9660;</h2><div id="shortList"></div></div>
      <div class="card long"><h2>LONG &#9650;</h2><div id="longList"></div></div>
    </div>
  </section>
  <section class="panel" id="panel-historico">
    <div class="card">
      <div class="field"><label>Filtrar por dia</label><input type="date" id="filterDay"></div>
      <div class="field"><label>Filtrar por mes</label><input type="month" id="filterMonth"></div>
      <div id="historyTotals"></div>
      <div id="historyRows"></div>
    </div>
  </section>
  <section class="panel" id="panel-ajustes">
    <div class="card">
      <div class="field"><label>Passo</label><input id="setStep" type="number" step="any"></div>
      <div class="field"><label>Qtd por lado</label><input id="setCount" type="number" step="1" min="1"></div>
      <div class="field"><label>Qty</label><input id="setQty" type="number" step="any"></div>
      <div class="field"><label>Lucro meta (USDT)</label><input id="setTarget" type="number" step="any"></div>
      <div class="field"><label>Leverage</label><input id="setLeverage" type="number" step="1"></div>
      <div class="field"><label>Modo</label><select id="setMode"><option value="PAPEL">PAPEL</option><option value="REAL">REAL</option><option value="TESTE">TESTE</option></select></div>
      <div class="label" id="saveResult"></div>
      <button class="save" onclick="saveSettings()">Guardar Ajustes</button>
      <button class="save" style="margin-top:10px;background:#2a2a2a;color:#fff" onclick="testBybit()">Testar ligacao Bybit</button>
      <div id="diagResult" class="label" style="margin-top:10px"></div>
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
  document.getElementById("message").textContent = current.message || "";
  var liveCls = profitClass(current.live_profit);
  document.getElementById("statusLine").innerHTML = "<span>Hora: <b>" + (current.last_price_at || "--") + "</b></span><span>Preco: <b>" + fmt(current.price) + "</b></span><span>Conta: <b>" + (current.balance === null ? "--" : money(current.balance)) + "</b></span><span>Operacao: <b>" + (current.running ? "A operar" : "Parado") + (current.closing_only ? " - FECHAR SO" : "") + "</b></span><span>P&amp;L vivo: <b class='live " + liveCls + "'>" + money(current.live_profit) + "</b></span><span>Fonte: <b>" + (current.price_source || "--") + "</b></span>";
  document.getElementById("pillMode").textContent = "Modo: " + (current.effective_mode || current.settings.mode);
  var btn = document.getElementById("mainBtn");
  if (btn) { btn.textContent = current.running ? "PARAR ROBO" : "INICIAR BOT"; btn.className = "bigbtn " + (current.running ? "stop" : "start"); }
  document.getElementById("balance").textContent = current.balance === null ? "--" : money(current.balance);
  document.getElementById("balance").className = "big " + (Number(current.balance) < 0 ? "negative" : "");
  document.getElementById("balanceNote").textContent = current.effective_mode === "REAL" ? "Saldo da carteira Bybit" : (Number(current.settings.initial_paper_balance).toFixed(0) + " + lucro total - taxas de abertura pagas (" + fmt(current.taxas_abertura_pagas) + ")");
  document.getElementById("totalProfit").textContent = money(current.total_profit);
  document.getElementById("totalProfit").className = "big " + (Number(current.total_profit) < 0 ? "negative" : "positive");
  document.getElementById("livePrice").textContent = current.price ? Number(current.price).toFixed(2) : "--";
  document.getElementById("priceSource").textContent = "Fonte: " + (current.price_source || "--");
  document.getElementById("realized").textContent = money(current.realized_profit);
  document.getElementById("realized").className = "big " + profitClass(current.realized_profit);
  document.getElementById("liveProfit").textContent = money(current.live_profit);
  document.getElementById("liveProfit").className = "big " + profitClass(current.live_profit);
  document.getElementById("modeLabel").textContent = current.effective_mode || current.settings.mode;
  document.getElementById("savedModeLabel").textContent = "Guardado: " + (current.saved_mode || current.settings.mode);
  document.getElementById("modeWarning").textContent = current.mode_warning || "";
  document.getElementById("contaError").textContent = current.conta_error ? ("Conta Bybit: " + current.conta_error) : "";
  document.getElementById("bybitError").textContent = current.bybit_error ? ("Sem leitura Bybit: " + current.bybit_error + " - a tentar outra vez a cada segundo.") : "";
  document.getElementById("openList").innerHTML = current.open.length ? current.open.map(function(o) { var t = o.side === "LONG" ? Number(o.entry) + Number(current.settings.step) : Number(o.entry) - Number(current.settings.step); return "<div class=order><span>" + o.side + " · " + o.status + "</span><span>" + fmt(o.entry) + " &#8594; " + fmt(t) + "</span><span class='profit " + profitClass(netLive(o)) + "'>" + money(netLive(o)) + "</span></div>"; }).join("") : "Sem ordens ACTIVE.";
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
  var arrow = o.side === "LONG" ? "&#9650;" : "&#9660;";
  return "<div class=order><span>" + arrow + " " + o.side + " · " + o.status + "</span><span>" + fmt(base) + " &#8594; " + fmt(target) + "</span><span class='profit " + profitClass(profit) + "'>" + money(profit) + "</span></div>";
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
    if (!refInserted && price >= Number(o.price)) { html += "<div class=refbar><span>Ref: preco atual</span><span>" + fmt(price) + "</span></div>"; refInserted = true; }
    html += orderRow(o);
  });
  if (!refInserted) html += "<div class=refbar><span>Ref: preco atual</span><span>" + fmt(price) + "</span></div>";
  el.innerHTML = html;
}
function listSide(side) {
  const rows = current.orders.filter(function(o) { return o.side === side; });
  if (!rows.length) return "Sem ordens.";
  rows.sort(function(a, b) { return side === "LONG" ? Number(a.price) - Number(b.price) : Number(b.price) - Number(a.price); });
  return rows.map(function(o) { return orderRow(o); }).join("");
}
function fillSettings() {
  const s = current.settings;
  if (document.activeElement && (document.activeElement.tagName === "INPUT" || document.activeElement.tagName === "SELECT")) return;
  document.getElementById("setStep").value = s.step;
  document.getElementById("setCount").value = s.orders_per_side;
  document.getElementById("setQty").value = s.qty;
  document.getElementById("setTarget").value = s.target_profit;
  document.getElementById("setLeverage").value = s.leverage;
  document.getElementById("setMode").value = current.saved_mode || s.mode;
}
async function saveSettings() {
  const body = { step: document.getElementById("setStep").value, orders_per_side: document.getElementById("setCount").value, qty: document.getElementById("setQty").value, target_profit: document.getElementById("setTarget").value, leverage: document.getElementById("setLeverage").value, mode: document.getElementById("setMode").value };
  const r = await fetch("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  let saved = body.mode;
  try { const d = await r.json(); if (d && (d.saved_mode || (d.settings && d.settings.mode))) saved = d.saved_mode || d.settings.mode; } catch (e) {}
  const el = document.getElementById("saveResult");
  if (el) el.textContent = "Guardado: " + saved;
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
      row.style.margin = "8px 0";
      row.style.color = p.ok ? "#00e676" : "#ff5252";
      row.textContent = (p.ok ? "OK  " : "ERRO  ") + p.passo + ": " + p.detalhe;
      el.appendChild(row);
    });
  } catch (e) { el.textContent = "Erro ao testar: " + e; }
}
async function startBot() { const r = await fetch("/api/start", { method: "POST" }); if (!r.ok) { try { const d = await r.json(); document.getElementById("message").textContent = d.message || "Sem preco da Bybit."; } catch (e) {} } await loadState(); }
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
  document.getElementById("historyTotals").innerHTML = "<p>LONG: " + money(longTotal) + " | SHORT: " + money(shortTotal) + " | Total: " + money(total) + " (" + (total / base * 100).toFixed(2) + "% sobre saldo da operacao)</p><p>Todas as ordens fechadas (sem filtro) = Lucro obtido: <b>" + money(allTotal) + "</b></p>";
  document.getElementById("historyRows").innerHTML = rows.length ? rows.map(function(h) { var hora = String(h.closed_at || "").slice(11) || String(h.closed_at || ""); return "<div class=histrow><div><b>" + h.side + "</b> · " + hora + " · <span class='" + profitClass(h.profit) + "'>" + money(h.profit) + "</span></div><div><small>" + fmt(h.entry) + " &#8594; " + fmt(h.exit) + " · Alvo real / Trava real: " + (h.target === null ? "--" : fmt(h.target)) + " / " + (h.trailing === null ? "--" : fmt(h.trailing)) + "</small></div></div>"; }).join("") : "Sem historico.";
}
document.getElementById("filterDay").addEventListener("change", renderHistory);
document.getElementById("filterMonth").addEventListener("change", renderHistory);
function drawChart() {
  const canvas = document.getElementById("chart");
  if (!canvas || !current) return;
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const points = current.price_history.map(function(p) { return p.price; });
  ctx.fillStyle = "#fff";
  if (points.length < 2) { ctx.fillText("A aguardar preco vivo...", 20, 40); return; }
  let min = Math.min.apply(null, points);
  let max = Math.max.apply(null, points);
  const pad = Math.max((max - min) * 0.2, Number(current.settings.step) || 1);
  min -= pad; max += pad;
  const labels = [];
  current.orders.forEach(function(o) { labels.push({ price: o.price, text: o.side + " " + Number(o.price).toFixed(0) }); });
  labels.sort(function(a, b) { return b.price - a.price; });
  const y = function(p) { return 20 + (max - p) / (max - min) * 330; };
  ctx.strokeStyle = "#333";
  let lastLabelY = -999;
  labels.forEach(function(item) {
    const yy = y(item.price);
    ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(canvas.width, yy); ctx.stroke();
    if (Math.abs(yy - lastLabelY) >= 18) { ctx.fillStyle = "#fff"; ctx.fillText(item.text, 10, yy - 5); lastLabelY = yy; }
  });
  ctx.strokeStyle = "#00e676"; ctx.lineWidth = 2; ctx.beginPath();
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
