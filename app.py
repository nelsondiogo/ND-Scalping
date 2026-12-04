# ND-SCALPING V6 - app.py
# Flask + interface. Motor em trading.py, Bybit em exchange_management.py,
# constantes em config.py. Start command no Render: python app.py

import os
import threading

from flask import Flask, jsonify, render_template_string, request

import trading

app = Flask(__name__)


@app.route("/")
def index():
    return render_template_string(PAGE)


@app.route("/api/state")
def api_state():
    response = jsonify(trading.public_state())
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


@app.route("/api/start", methods=["POST"])
def api_start():
    ok, message = trading.start_cycle()
    return jsonify({"ok": ok, "message": message}), (200 if ok else 503)


@app.route("/api/stop", methods=["POST"])
def api_stop():
    ok, message = trading.stop_cycle()
    return jsonify({"ok": ok, "message": message})


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        payload = trading.update_settings(data)
        payload["ok"] = True
        return jsonify(payload)
    return jsonify(trading.settings_payload())


PAGE = r"""
<!doctype html>
<html lang="pt">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ND-SCALPING V6</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; background: #f6f7f9; color: #17191d; font-family: Arial, sans-serif; }
  header { background: #fff; border-bottom: 1px solid #e4e6ea; padding: 18px 20px; }
  h1 { margin: 0; font-size: 24px; }
  .sub { color: #667085; margin-top: 4px; }
  main { max-width: 1180px; margin: 0 auto; padding: 18px; }
  .tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 16px; }
  .tab { border: 1px solid #d8dce2; background: #fff; padding: 10px 16px; border-radius: 999px; cursor: pointer; font-weight: 700; }
  .tab.active { background: #17191d; color: #fff; }
  .panel { display: none; }
  .panel.active { display: block; }
  .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
  .card { background: #fff; border: 1px solid #e4e6ea; border-radius: 16px; padding: 16px; box-shadow: 0 2px 8px rgba(20,24,30,0.04); }
  .warning { background: #fff7e6; border: 1px solid #f2d49b; color: #5f4a17; padding: 10px 14px; border-radius: 12px; margin-bottom: 14px; font-weight: 700; }
  .warning:empty { display: none; }
  .label { color: #667085; font-size: 13px; }
  .big { font-size: 30px; font-weight: 800; margin-top: 6px; }
  .positive { color: #15803d; }
  .negative { color: #b42318; }
  .actions { display: flex; gap: 10px; margin: 16px 0; }
  button { border: 0; border-radius: 12px; padding: 13px 18px; font-weight: 800; cursor: pointer; }
  .start { background: #15803d; color: #fff; flex: 1; }
  .stop { background: #b42318; color: #fff; flex: 1; }
  .save { background: #17191d; color: #fff; }
  canvas { width: 100%; height: 380px; background: #fff; border: 1px solid #e4e6ea; border-radius: 16px; }
  .market { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 14px; }
  .order { display: flex; justify-content: space-between; padding: 10px 0; border-bottom: 1px solid #eef0f3; }
  .field { display: grid; gap: 6px; margin-bottom: 12px; }
  input, select { padding: 12px; border: 1px solid #d8dce2; border-radius: 10px; font-size: 16px; width: 100%; }
  table { width: 100%; border-collapse: collapse; }
  th, td { text-align: left; padding: 10px 6px; border-bottom: 1px solid #eef0f3; font-size: 14px; }
  .message { background: #fff7e6; border: 1px solid #f2d49b; padding: 12px 14px; border-radius: 12px; margin-bottom: 14px; }
  @media (max-width: 700px) { .grid, .market { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<header><h1>ND-SCALPING V6</h1><div class="sub" id="statusLine">A ligar ao preco vivo...</div></header>
<main>
  <div class="message" id="message">Pronto.</div>
  <div class="warning" id="modeWarning"></div>
  <div class="tabs">
    <button class="tab active" data-tab="dashboard">Dashboard</button>
    <button class="tab" data-tab="mercado">Mercado</button>
    <button class="tab" data-tab="historico">Historico</button>
    <button class="tab" data-tab="ajustes">Ajustes</button>
  </div>

  <section class="panel active" id="panel-dashboard">
    <div class="actions"><button class="start" onclick="startBot()">INICIAR</button><button class="stop" onclick="stopBot()">PARAR</button></div>
    <div class="grid">
      <div class="card"><div class="label">Saldo</div><div class="big" id="balance">--</div></div>
      <div class="card"><div class="label">Lucro total</div><div class="big" id="totalProfit">--</div></div>
      <div class="card"><div class="label">Preco vivo</div><div class="big" id="livePrice">--</div></div>
      <div class="card"><div class="label">Lucro obtido</div><div class="big" id="realized">--</div></div>
      <div class="card"><div class="label">Lucro vivo</div><div class="big" id="liveProfit">--</div></div>
      <div class="card"><div class="label">Modo</div><div class="big" id="modeLabel">PAPEL</div><div class="label" id="savedModeLabel"></div></div>
    </div>
    <h2>Abertas</h2>
    <div class="card" id="openList">Sem ordens ACTIVE.</div>
  </section>

  <section class="panel" id="panel-mercado">
    <canvas id="chart" width="1100" height="380"></canvas>
    <div class="market">
      <div class="card"><h2>LONG</h2><div id="longList"></div></div>
      <div class="card"><h2>SHORT</h2><div id="shortList"></div></div>
    </div>
  </section>

  <section class="panel" id="panel-historico">
    <div class="card">
      <div class="field"><label>Filtrar por dia</label><input type="date" id="filterDay"></div>
      <div class="field"><label>Filtrar por mes</label><input type="month" id="filterMonth"></div>
      <div id="historyTotals"></div>
      <div style="overflow:auto"><table><thead><tr><th>Lado</th><th>Entrada - Fecho</th><th>Alvo real / Trava real</th><th>Lucro</th><th>Quando</th></tr></thead><tbody id="historyRows"></tbody></table></div>
    </div>
  </section>

  <section class="panel" id="panel-ajustes">
    <div class="card">
      <div class="field"><label>Passo</label><input id="setStep" type="number" step="any"></div>
      <div class="field"><label>Qtd por lado</label><input id="setCount" type="number" step="1" min="1"></div>
      <div class="field"><label>Qty</label><input id="setQty" type="number" step="any"></div>
      <div class="field"><label>Lucro meta (USDT)</label><input id="setTarget" type="number" step="any"></div>
      <div class="field"><label>Leverage</label><input id="setLeverage" type="number" step="1"></div>
      <div class="field"><label>Modo</label><select id="setMode"><option value="PAPEL">PAPEL</option><option value="REAL">REAL</option></select></div>
      <div class="label" id="saveResult"></div>
      <button class="save" onclick="saveSettings()">Guardar Ajustes</button>
    </div>
  </section>
</main>
<script>
let current = null;
function money(v) { return Number(v || 0).toFixed(2) + " USDT"; }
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
  document.getElementById("message").textContent = current.message || "";
  document.getElementById("statusLine").textContent = (current.running ? "A operar" : "Parado") + (current.closing_only ? " - FECHAR SO" : "") + " - " + (current.last_price_at || "");
  document.getElementById("balance").textContent = money(current.balance);
  document.getElementById("balance").className = "big " + (Number(current.balance) < 0 ? "negative" : "");
  document.getElementById("totalProfit").textContent = money(current.total_profit);
  document.getElementById("totalProfit").className = "big " + (Number(current.total_profit) < 0 ? "negative" : "positive");
  document.getElementById("livePrice").textContent = current.price ? Number(current.price).toFixed(2) : "--";
  document.getElementById("realized").textContent = money(current.realized_profit);
  document.getElementById("liveProfit").textContent = money(current.live_profit);
  document.getElementById("modeLabel").textContent = current.effective_mode || current.settings.mode;
  document.getElementById("savedModeLabel").textContent = "Guardado: " + (current.saved_mode || current.settings.mode);
  document.getElementById("modeWarning").textContent = current.mode_warning || "";
  document.getElementById("openList").innerHTML = current.open.length ? current.open.map(function(o) { return "<div class=order><span>" + o.side + " · " + o.status + "</span><span>" + Number(o.entry).toFixed(2) + "</span></div>"; }).join("") : "Sem ordens ACTIVE.";
  document.getElementById("longList").innerHTML = listSide("LONG");
  document.getElementById("shortList").innerHTML = listSide("SHORT");
  fillSettings();
  renderHistory();
  drawChart();
}
function listSide(side) {
  const rows = current.orders.filter(function(o) { return o.side === side; });
  if (!rows.length) return "Sem ordens.";
  return rows.map(function(o) { return "<div class=order><span>" + o.side + " · " + o.status + "</span><span>" + Number(o.price).toFixed(2) + "</span></div>"; }).join("");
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
async function startBot() { await fetch("/api/start", { method: "POST" }); await loadState(); }
async function stopBot() { await fetch("/api/stop", { method: "POST" }); await loadState(); }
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
  document.getElementById("historyTotals").innerHTML = "<p>LONG: " + money(longTotal) + " | SHORT: " + money(shortTotal) + " | Total: " + money(total) + " (" + (total / base * 100).toFixed(2) + "% sobre saldo da operacao)</p>";
  document.getElementById("historyRows").innerHTML = rows.map(function(h) { return "<tr><td>" + h.side + "</td><td>" + Number(h.entry).toFixed(2) + " - " + Number(h.exit).toFixed(2) + "</td><td>" + (h.target === null ? "--" : Number(h.target).toFixed(2)) + " / " + (h.trailing === null ? "--" : Number(h.trailing).toFixed(2)) + "</td><td>" + money(h.profit) + "</td><td>" + h.closed_at + "</td></tr>"; }).join("");
}
document.getElementById("filterDay").addEventListener("change", renderHistory);
document.getElementById("filterMonth").addEventListener("change", renderHistory);
function drawChart() {
  const canvas = document.getElementById("chart");
  if (!canvas || !current) return;
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const points = current.price_history.map(function(p) { return p.price; });
  if (points.length < 2) { ctx.fillText("A aguardar preco vivo...", 20, 40); return; }
  let min = Math.min.apply(null, points);
  let max = Math.max.apply(null, points);
  const pad = Math.max((max - min) * 0.2, Number(current.settings.step) || 1);
  min -= pad; max += pad;
  const labels = [];
  current.orders.forEach(function(o) { labels.push({ price: o.price, text: o.side + " " + Number(o.price).toFixed(0) }); });
  labels.sort(function(a, b) { return b.price - a.price; });
  const y = function(p) { return 20 + (max - p) / (max - min) * 330; };
  ctx.strokeStyle = "#d8dce2";
  let lastLabelY = -999;
  labels.forEach(function(item) {
    const yy = y(item.price);
    ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(canvas.width, yy); ctx.stroke();
    if (Math.abs(yy - lastLabelY) >= 18) { ctx.fillStyle = "#17191d"; ctx.fillText(item.text, 10, yy - 5); lastLabelY = yy; }
  });
  ctx.strokeStyle = "#17191d"; ctx.lineWidth = 2; ctx.beginPath();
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
    threading.Thread(target=trading.engine_loop, daemon=True).start()
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
