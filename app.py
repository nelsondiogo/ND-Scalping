# ND-SCALPING V8.1 - app.py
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
<title>ND-SCALPING V8.1</title>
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
  header { display:flex; justify-content:space-between; align-items:center; gap:10px;
           padding:12px 16px; border-bottom:1px solid var(--line); background:var(--bg);
          position:sticky; top:0; z-index:10; flex-wrap:wrap; }
  .brand { font-size:16px; font-weight:800; letter-spacing:.13em; }
  .brand span { color:var(--green); }
  .brand small { color:var(--muted2); font-size:11px; letter-spacing:.05em; }
  .pills { display:flex; gap:6px; flex-wrap:wrap; align-items:center; }
  .pill { border:1px solid var(--line); border-radius:999px; padding:4px 11px;
          font-size:11px; font-weight:700; color:var(--muted); background:var(--panel); }
  .pill b { color:var(--txt); }
  .pill.estado { border-color:var(--line); }
  .pill.estado.on { color:var(--green); border-color:rgba(34,197,94,.5); }
  .pill.estado.off { color:var(--muted); }
  /* ---------- faixa de stats (grid responsivo, nunca se sobrepoe) ---------- */
  .stats { display:grid; grid-template-columns:repeat(auto-fit, minmax(148px, 1fr));
           gap:8px; padding:10px 16px 0; }
  .stat { background:var(--panel2); border:1px solid var(--line); border-radius:12px; padding:9px 12px; min-width:0; }
  .stat .k { font-size:9.5px; font-weight:700; letter-spacing:.09em; text-transform:uppercase; color:var(--muted2); }
  .stat .v { font-size:15px; font-weight:700; margin-top:3px; font-variant-numeric:tabular-nums;
             white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .stat .v small { font-size:10.5px; font-weight:600; color:var(--muted); }
  .positive { color:var(--green)!important; } .negative { color:var(--red)!important; }
  /* ---------- corpo ---------- */
  main { max-width:1180px; margin:0 auto; padding:12px 16px 130px; }
  .warn { border:1px solid #4a3b12; background:#1c1607; color:var(--amber);
          padding:9px 13px; border-radius:11px; margin-top:10px; font-size:12.5px; font-weight:600; }
  .warn.erro { border-color:#4a1d1d; background:#1c0707; color:#f87171; }
  .warn:empty { display:none; }
  .message { background:var(--panel); border:1px solid var(--line); padding:10px 13px;
             border-radius:11px; margin-top:10px; font-size:12.5px; color:var(--muted);
             display:flex; justify-content:space-between; gap:10px; flex-wrap:wrap; }
  .message b { color:var(--txt); font-weight:600; }
  /* ---------- tabs ---------- */
  .tabs { position:fixed; left:0; right:0; bottom:0; display:flex; gap:6px;
          padding:10px 12px calc(10px + env(safe-area-inset-bottom));
          background:rgba(11,13,16,.94); backdrop-filter:blur(10px);
          border-top:1px solid var(--line); z-index:20; }
  .tab { border:1px solid var(--line); background:var(--panel); color:var(--muted);
         padding:12px 8px; border-radius:11px; cursor:pointer; font-weight:700; flex:1; font-size:13px; }
  .tab.active { background:var(--green); color:#04120a; border-color:var(--green); }
  .panel { display:none; } .panel.active { display:block; }
  /* ---------- cartoes ---------- */
  .grid { display:grid; grid-template-columns:repeat(auto-fit, minmax(230px, 1fr)); gap:10px; margin-top:12px; }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:14px 16px; }
  .label { color:var(--muted2); font-size:10.5px; font-weight:700; letter-spacing:.09em; text-transform:uppercase; }
  .big { font-size:24px; font-weight:750; margin-top:5px; font-variant-numeric:tabular-nums; white-space:nowrap; }
  .sub { color:var(--muted); font-size:11.5px; margin-top:4px; line-height:1.45; }
  h2 { font-size:11.5px; font-weight:800; letter-spacing:.13em; text-transform:uppercase;
       color:var(--muted2); margin:22px 0 8px; }
  button { border:0; border-radius:12px; padding:13px 18px; font-weight:800; cursor:pointer; font-family:inherit; }
  .bigbtn { width:100%; min-height:60px; font-size:18px; letter-spacing:.08em; margin-top:12px; }
  .start { background:var(--green); color:#04120a; }
  .stop { background:var(--red); color:#fff; }
  .save { background:var(--green); color:#04120a; width:100%; min-height:48px; font-size:14.5px; }
  /* ---------- listas ---------- */
  .order { display:flex; justify-content:space-between; align-items:center; gap:8px;
           padding:10px 2px; border-bottom:1px solid var(--line); font-size:13px; flex-wrap:wrap; }
  .order:last-child { border-bottom:0; }
  .order .tag { font-weight:800; font-size:10.5px; letter-spacing:.05em; padding:3px 8px; border-radius:6px; }
  .tag.LONG { background:rgba(34,197,94,.12); color:var(--green); }
  .tag.SHORT { background:rgba(239,68,68,.12); color:var(--red); }
  .tag.PENDING { background:rgba(139,149,165,.12); color:var(--muted); }
  .tag.ACTIVE { background:rgba(251,191,36,.12); color:var(--amber); }
  .order .nums { color:var(--muted); font-size:12px; font-variant-numeric:tabular-nums; }
  .order .profit { font-weight:700; font-size:13px; white-space:nowrap; font-variant-numeric:tabular-nums; }
  .refbar { background:rgba(251,191,36,.1); border:1px dashed rgba(251,191,36,.45); color:var(--amber);
            border-radius:9px; padding:7px 12px; font-weight:700; font-size:11.5px; letter-spacing:.05em;
            display:flex; justify-content:space-between; gap:10px; margin:5px 0; }
  .histrow { padding:10px 2px; border-bottom:1px solid var(--line); font-size:12.5px; }
  .histrow:last-child { border-bottom:0; }
  .histrow small { color:var(--muted); font-size:11px; }
  .vazio { color:var(--muted2); font-size:12.5px; padding:6px 2px; }
  /* ---------- mercado ---------- */
  canvas { width:100%; height:320px; background:var(--panel2); border:1px solid var(--line); border-radius:14px; }
  .market { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-top:12px; }
  .market h3 { margin:0 0 4px; font-size:11.5px; letter-spacing:.12em; text-transform:uppercase; }
  .m-long h3 { color:var(--green); } .m-short h3 { color:var(--red); }
  /* ---------- ajustes ---------- */
  .field { display:grid; gap:5px; margin-bottom:13px; }
  .field label { font-size:12px; font-weight:700; color:var(--muted); }
  .field .hint { font-size:11px; color:var(--muted2); line-height:1.45; }
  input, select { padding:11px; border:1px solid var(--line); border-radius:10px; font-size:15px; width:100%;
                  background:var(--panel2); color:var(--txt); font-family:inherit; }
  input:focus, select:focus { outline:none; border-color:var(--green); }
  .filters { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
  @media (max-width:640px) { .market { grid-template-columns:1fr; } .big { font-size:20px; }
                             .stats { grid-template-columns:repeat(2, 1fr); } }
</style>
</head>
<body>
<header>
  <div class="brand">ND-<span>SCALPING</span> <small>V8.1</small></div>
  <div class="pills">
    <span class="pill estado off" id="pillEstado">PARADO</span>
    <span class="pill">Modo <b id="pillMode">PAPEL</b></span>
    <span class="pill"><b>BTC</b> Perp</span>
  </div>
</header>

<div class="stats" id="statsLine"></div>

<main>
  <div class="warn" id="modeWarning"></div>
  <div class="warn erro" id="contaError"></div>
  <div class="warn erro" id="bybitError"></div>
  <div class="message"><span id="message">Pronto.</span><span id="clockNote" style="color:var(--muted2)"></span></div>

  <div class="tabs">
    <button class="tab active" data-tab="dashboard">Dashboard</button>
    <button class="tab" data-tab="mercado">Mercado</button>
    <button class="tab" data-tab="historico">Historico</button>
    <button class="tab" data-tab="ajustes">Ajustes</button>
  </div>

  <section class="panel active" id="panel-dashboard">
    <button class="bigbtn start" id="mainBtn" onclick="toggleBot()">INICIAR BOT</button>
    <div class="grid">
      <div class="card"><div class="label">Saldo</div><div class="big" id="balance">--</div><div class="sub" id="balanceNote"></div></div>
      <div class="card"><div class="label">Lucro total (ciclo)</div><div class="big" id="totalProfit">--</div><div class="sub">obtido + vivo deste ciclo</div></div>
      <div class="card"><div class="label">Preco vivo</div><div class="big" id="livePrice">--</div><div class="sub" id="priceSource"></div></div>
      <div class="card"><div class="label">Lucro obtido (ciclo)</div><div class="big" id="realized">--</div><div class="sub">bate certo com o Historico "sem filtro"</div></div>
      <div class="card"><div class="label">Lucro vivo</div><div class="big" id="liveProfit">--</div><div class="sub">ativas agora, ja com taxa de fecho</div></div>
      <div class="card"><div class="label">Acumulado (sempre)</div><div class="big" id="realizedAll">--</div><div class="sub" id="fechosNote"></div></div>
    </div>
    <h2>Abertas agora</h2>
    <div class="card" id="openList"><div class="vazio">Sem ordens ativas.</div></div>
    <h2>Metricas de risco por ativa</h2>
    <div class="grid">
      <div class="card"><div class="label">Lucro por volta</div><div class="big" id="voltaLiq">--</div><div class="sub">passo x qty - taxas (abertura ja paga)</div></div>
      <div class="card"><div class="label">Pior caso por ativa (stop)</div><div class="big negative" id="riscoAtiva">--</div><div class="sub" id="stopNote"></div></div>
      <div class="card"><div class="label">Intervalo anti-rajada</div><div class="big" id="gapView">--</div><div class="sub">minimo entre entradas do mesmo lado (timeout 90 s)</div></div>
    </div>
  </section>

  <section class="panel" id="panel-mercado">
    <canvas id="chart" width="1100" height="320"></canvas>
    <h2>Grid (ordem de preco)</h2>
    <div class="card" id="gridList"><div class="vazio">Sem ordens. Carrega INICIAR BOT.</div></div>
    <div class="market">
      <div class="card m-long"><h3>&#9650; LONG</h3><div id="longList"></div></div>
      <div class="card m-short"><h3>&#9660; SHORT</h3><div id="shortList"></div></div>
    </div>
  </section>

  <section class="panel" id="panel-historico">
    <div class="card">
      <div class="filters">
        <div class="field"><label>Filtrar por dia</label><input type="date" id="filterDay"></div>
        <div class="field"><label>Filtrar por mes</label><input type="month" id="filterMonth"></div>
      </div>
      <div id="historyTotals" class="sub" style="margin-bottom:10px;"></div>
      <div id="historyRows"></div>
    </div>
  </section>

  <section class="panel" id="panel-ajustes">
    <div class="card">
      <div class="field"><label>Passo (USDT)</label><input id="setStep" type="number" step="any"><div class="hint">Distancia entre a entrada e o alvo de cada ordem, e entre grelhas.</div></div>
      <div class="field"><label>Qtd por lado</label><input id="setCount" type="number" step="1" min="1"><div class="hint">Max 10. Em REAL com margem pequena usa 2-3.</div></div>
      <div class="field"><label>Qty (BTC por ordem)</label><input id="setQty" type="number" step="any"><div class="hint" id="qtyHint">Minimo Bybit: valor de mercado >= 100 USDT por ordem.</div></div>
      <div class="field"><label>Stop de sangramento (nº de passos)</label><input id="setStop" type="number" step="1" min="1"><div class="hint">Perda maxima por ativa = passos x passo x qty. Fecha a ativa no negativo so neste limite. 5-8 e o equilibrio.</div></div>
      <div class="field"><label>Intervalo anti-rajada (USDT, 0 = automatico)</label><input id="setGap" type="number" step="any"><div class="hint" id="gapHint">Automatico = 50% do passo. Timeout de 90 s impede que um lado fique parado.</div></div>
      <div class="field"><label>Lucro meta do ciclo (USDT, 0 = sem meta)</label><input id="setTarget" type="number" step="any"><div class="hint">Ao atingir, o bot fecha as ativas e para sozinho.</div></div>
      <div class="field"><label>Leverage</label><input id="setLeverage" type="number" step="1"><div class="hint">Com o stop rigido, 5x-10x fica longe da liquidação.</div></div>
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
function stat(k, v) { return "<div class=stat><div class=k>" + k + "</div><div class=v>" + v + "</div></div>"; }
function render() {
  if (!current) return;
  current.price = current.preco_atual != null ? current.preco_atual : current.price;
  var estado = current.running ? (current.closing_only ? "A FECHAR SO" : "A OPERAR") : "PARADO";
  var pill = document.getElementById("pillEstado");
  pill.textContent = estado;
  pill.className = "pill estado " + (current.running ? "on" : "off");
  document.getElementById("statsLine").innerHTML =
    stat("Preco", fmt(current.price) + " <small>USD</small>") +
    stat("Saldo", current.balance === null ? "--" : money(current.balance)) +
    stat("P&amp;L vivo", "<span class='" + profitClass(current.live_profit) + "'>" + money(current.live_profit) + "</span>") +
    stat("Lucro ciclo", "<span class='" + profitClass(current.total_profit) + "'>" + money(current.total_profit) + "</span>") +
    stat("Intervalo", fmt(current.gap) + " <small>USDT</small>") +
    stat("Stop / ativa", money(-current.risco_por_ativa)) +
    stat("Atualizado", (current.last_price_at || "--") + " <small>" + (current.price_source || "") + "</small>");
  document.getElementById("clockNote").textContent = "Hora: " + (current.last_price_at || "--") + " | Fonte: " + (current.price_source || "--");
  document.getElementById("message").innerHTML = "<b>" + (current.message || "") + "</b>";
  document.getElementById("pillMode").textContent = current.effective_mode || current.settings.mode;
  var btn = document.getElementById("mainBtn");
  btn.textContent = current.running ? "PARAR ROBO" : "INICIAR BOT";
  btn.className = "bigbtn " + (current.running ? "stop" : "start");
  document.getElementById("balance").textContent = current.balance === null ? "--" : money(current.balance);
  document.getElementById("balance").className = "big " + (Number(current.balance) < 0 ? "negative" : "");
  document.getElementById("balanceNote").textContent = current.effective_mode === "REAL" ? "carteira Bybit (USDT)" : Number(current.settings.initial_paper_balance).toFixed(0) + " + lucro - taxas de abertura (" + fmt(current.taxas_abertura_pagas) + ")";
  document.getElementById("totalProfit").textContent = money(current.total_profit);
  document.getElementById("totalProfit").className = "big " + profitClass(current.total_profit);
  document.getElementById("livePrice").textContent = current.price ? Number(current.price).toFixed(2) : "--";
  document.getElementById("priceSource").textContent = "fonte: " + (current.price_source || "--");
  document.getElementById("realized").textContent = money(current.realized_profit);
  document.getElementById("realized").className = "big " + profitClass(current.realized_profit);
  document.getElementById("liveProfit").textContent = money(current.live_profit);
  document.getElementById("liveProfit").className = "big " + profitClass(current.live_profit);
  document.getElementById("realizedAll").textContent = money(current.realized_all);
  document.getElementById("realizedAll").className = "big " + profitClass(current.realized_all);
  document.getElementById("fechosNote").textContent = current.fechos_total + " ordens fechadas desde o arranque";
  document.getElementById("voltaLiq").textContent = "+ " + money(current.lucro_por_volta);
  document.getElementById("riscoAtiva").textContent = "- " + money(current.risco_por_ativa);
  document.getElementById("stopNote").textContent = current.stop_steps + " passos x " + fmt(current.settings.step) + " USDT x qty";
  document.getElementById("gapView").textContent = fmt(current.gap) + " USDT";
  document.getElementById("modeWarning").textContent = current.mode_warning || "";
  document.getElementById("contaError").textContent = current.conta_error ? ("Conta Bybit: " + current.conta_error) : "";
  document.getElementById("bybitError").textContent = current.bybit_error ? ("Sem leitura Bybit: " + current.bybit_error) : "";
  document.getElementById("openList").innerHTML = current.open.length ? current.open.map(function(o) { return orderRow(o); }).join("") : "<div class='vazio'>Sem ordens ativas.</div>";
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
  var stopAt = o.side === "LONG" ? base - Number(current.stop_steps) * Number(current.settings.step)
                                 : base + Number(current.stop_steps) * Number(current.settings.step);
  return "<div class=order><span><span class='tag " + o.side + "'>" + o.side + "</span> <span class='tag " + o.status + "' style='margin-left:5px;'>" + o.status + "</span></span>" +
    "<span class=nums>" + fmt(base) + " &#8594; alvo " + fmt(target) + (o.status === "ACTIVE" ? " | stop " + fmt(stopAt) : "") + "</span>" +
    "<span class='profit " + profitClass(profit) + "'>" + (o.status === "ACTIVE" ? money(profit) : "&#183;") + "</span></div>";
}
function renderGrid() {
  var el = document.getElementById("gridList");
  if (!el) return;
  if (!current.orders.length) { el.innerHTML = "<div class='vazio'>Sem ordens. Carrega INICIAR BOT.</div>"; return; }
  var rows = current.orders.slice().sort(function(a, b) { return Number(b.price) - Number(a.price); });
  var html = "", refInserted = false, price = Number(current.price || 0);
  rows.forEach(function(o) {
    if (!refInserted && price >= Number(o.price)) { html += "<div class=refbar><span>&#9679; PRECO ATUAL</span><span>" + fmt(price) + "</span></div>"; refInserted = true; }
    html += orderRow(o);
  });
  if (!refInserted) html += "<div class=refbar><span>&#9679; PRECO ATUAL</span><span>" + fmt(price) + "</span></div>";
  el.innerHTML = html;
}
function listSide(side) {
  var rows = current.orders.filter(function(o) { return o.side === side; });
  if (!rows.length) return "<div class='vazio'>Sem ordens.</div>";
  rows.sort(function(a, b) { return Number(b.price) - Number(a.price); });
  return rows.map(function(o) { return orderRow(o); }).join("");
}
function fillSettings() {
  var s = current.settings;
  if (document.activeElement && (document.activeElement.tagName === "INPUT" || document.activeElement.tagName === "SELECT")) return;
  document.getElementById("setStep").value = s.step;
  document.getElementById("setGap").value = s.gap;
  document.getElementById("setCount").value = s.orders_per_side;
  document.getElementById("setQty").value = s.qty;
  document.getElementById("setStop").value = s.stop_steps;
  document.getElementById("setTarget").value = s.target_profit;
  document.getElementById("setLeverage").value = s.leverage;
  document.getElementById("setMode").value = current.saved_mode || s.mode;
  var gh = document.getElementById("gapHint");
  if (gh) gh.textContent = (Number(s.gap) > 0 ? "Manual: " + Number(s.gap) + " USDT." : "Automatico = 50% do passo = " + fmt(current.gap) + " USDT.") + " Timeout de 90 s: nenhum lado fica parado por causa disto.";
  var qh = document.getElementById("qtyHint");
  if (qh && current.price) {
    var minq = Math.max(0.001, 100 / Number(current.price)) + 0.0005;
    qh.textContent = "Minimo Bybit: valor de mercado >= 100 USDT por ordem. Com BTC a " + fmt(current.price) + ", usa Qty >= " + minq.toFixed(4) + " BTC.";
  }
}
async function saveSettings() {
  var body = { step: document.getElementById("setStep").value, gap: document.getElementById("setGap").value,
    orders_per_side: document.getElementById("setCount").value, qty: document.getElementById("setQty").value,
    stop_steps: document.getElementById("setStop").value,
    target_profit: document.getElementById("setTarget").value, leverage: document.getElementById("setLeverage").value,
    mode: document.getElementById("setMode").value };
  await fetch("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  document.getElementById("saveResult").textContent = "Guardado.";
  await loadState();
}
async function testBybit() {
  var el = document.getElementById("diagResult");
  el.textContent = "A testar...";
  try {
    var r = await fetch("/api/diagnostico", { method: "POST" });
    var d = await r.json();
    el.textContent = "";
    d.passos.forEach(function(p) {
      var row = document.createElement("div");
      row.style.margin = "7px 0";
      row.style.color = p.ok ? "#22c55e" : "#ef4444";
      row.style.fontSize = "12.5px";
      row.textContent = (p.ok ? "OK  " : "ERRO  ") + p.passo + ": " + p.detalhe;
      el.appendChild(row);
    });
  } catch (e) { el.textContent = "Erro ao testar: " + e; }
}
async function startBot() {
  var r = await fetch("/api/start", { method: "POST" });
  if (!r.ok) { try { var d = await r.json(); document.getElementById("message").innerHTML = "<b>" + (d.message || "Erro ao iniciar.") + "</b>"; } catch (e) {} }
  await loadState();
}
async function stopBot() { await fetch("/api/stop", { method: "POST" }); await loadState(); }
async function toggleBot() { if (current && current.running) { await stopBot(); } else { await startBot(); } }
function renderHistory() {
  var day = document.getElementById("filterDay").value;
  var month = document.getElementById("filterMonth").value;
  var rows = current.history.filter(function(h) {
    if (day && !String(h.closed_at).startsWith(day)) return false;
    if (month && !String(h.closed_at).startsWith(month)) return false;
    return true;
  });
  var longTotal = 0, shortTotal = 0;
  rows.forEach(function(h) { if (h.side === "LONG") longTotal += Number(h.profit); else shortTotal += Number(h.profit); });
  document.getElementById("historyTotals").innerHTML =
    "Filtro: LONG " + money(longTotal) + " | SHORT " + money(shortTotal) + " | Total " + money(longTotal + shortTotal) +
    " &nbsp;|&nbsp; Sem filtro = obtido do ciclo: <b style='color:var(--txt)'>" + money(current.realized_profit) + "</b>" +
    " &nbsp;|&nbsp; Fechos com stop: <b style='color:var(--txt)'>" + rows.filter(function(h){return h.reason==="Stop";}).length + "</b>";
  document.getElementById("historyRows").innerHTML = rows.length ? rows.map(function(h) {
    var hora = String(h.closed_at || "").slice(11) || String(h.closed_at || "");
    var cor = h.reason === "Stop" ? "style='background:rgba(239,68,68,.15);color:#f87171'" : "";
    return "<div class=histrow><div><span class='tag " + h.side + "'>" + h.side + "</span> &nbsp;" + hora + " &middot; <span class='" + profitClass(h.profit) + "' style='font-weight:700'>" + money(h.profit) + "</span> &middot; <span class=tag " + cor + ">" + (h.reason || "") + "</span></div><div><small>" + fmt(h.entry) + " &#8594; " + fmt(h.exit) + " &middot; alvo " + (h.target === null ? "--" : fmt(h.target)) + " / trava " + (h.trailing === null ? "--" : fmt(h.trailing)) + "</small></div></div>";
  }).join("") : "<div class='vazio'>Sem historico neste ciclo.</div>";
}
document.getElementById("filterDay").addEventListener("change", renderHistory);
document.getElementById("filterMonth").addEventListener("change", renderHistory);
function drawChart() {
  var canvas = document.getElementById("chart");
  if (!canvas || !current) return;
  var ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  var points = current.price_history.map(function(p) { return p.price; });
  ctx.fillStyle = "#8b95a5";
  ctx.font = "12px Inter, Arial";
  if (points.length < 2) { ctx.fillText("A aguardar preco vivo...", 20, 40); return; }
  var min = Math.min.apply(null, points), max = Math.max.apply(null, points);
  var pad = Math.max((max - min) * 0.2, Number(current.settings.step) || 1);
  min -= pad; max += pad;
  var labels = [];
  current.orders.forEach(function(o) { labels.push({ price: o.price, text: o.side + " " + Number(o.price).toFixed(0) }); });
  labels.sort(function(a, b) { return b.price - a.price; });
  function y(p) { return 20 + (max - p) / (max - min) * 270; }
  function o_color(t) { return t.indexOf("LONG") === 0 ? "#22c55e" : "#ef4444"; }
  ctx.strokeStyle = "#1d232e";
  var lastLabelY = -999;
  labels.forEach(function(item) {
    var yy = y(item.price);
    ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(canvas.width, yy); ctx.stroke();
    if (Math.abs(yy - lastLabelY) >= 18) { ctx.fillStyle = o_color(item.text); ctx.fillText(item.text, 10, yy - 5); lastLabelY = yy; }
  });
  var py = y(Number(current.price || 0));
  ctx.strokeStyle = "#fbbf24"; ctx.setLineDash([5, 5]);
  ctx.beginPath(); ctx.moveTo(0, py); ctx.lineTo(canvas.width, py); ctx.stroke();
  ctx.setLineDash([]);
  ctx.fillStyle = "#fbbf24"; ctx.fillText("preco " + Number(current.price || 0).toFixed(1), canvas.width - 120, py - 6);
  ctx.strokeStyle = "#22c55e"; ctx.lineWidth = 2; ctx.beginPath();
  points.forEach(function(p, i) { var x = i / Math.max(points.length - 1, 1) * canvas.width; if (i === 0) ctx.moveTo(x, y(p)); else ctx.lineTo(x, y(p)); });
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
