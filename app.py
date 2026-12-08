import hmac
import os
import threading

from flask import Flask, Response, jsonify, request, make_response

from config import effective_mode, mode_warning, normalize_settings, state, state_lock
from exchange_management import diagnostico
from trading import conta_loop, engine_loop, iniciar_robo, parar_robo, public_state

app = Flask(__name__)

PAGE = """<!doctype html>
<html lang="pt">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ND-SCALPING V8</title>
<style>
body{font:16px system-ui;background:#0b0d10;color:#e8ecf1;max-width:850px;margin:25px auto;padding:0 15px}
.card{background:#10131a;border:1px solid #27303d;border-radius:12px;padding:16px;margin:12px 0}
button,input,select{font:inherit;padding:10px;margin:4px;border-radius:8px}
button{cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere;color:#aab4c3}
</style>
</head>
<body>
<h1>ND-SCALPING V8</h1>
<div class="card">
  <button onclick="startBot()">Iniciar</button>
  <button onclick="stopBot()">Parar entradas</button>
  <button onclick="diagnose()">Diagnóstico</button>
  <p id="message">A carregar...</p>
  <pre id="state"></pre>
  <pre id="diagnostic"></pre>
</div>
<div class="card">
  <h2>Ajustes</h2>
  <label>Passo <input id="step" type="number" step="any"></label>
  <label>Ordens por lado <input id="count" type="number" min="1" max="10"></label>
  <label>Qty <input id="qty" type="number" step="any"></label>
  <label>Stop em passos <input id="stop" type="number" min="1"></label>
  <label>Modo
    <select id="mode"><option>PAPEL</option><option>TESTE</option><option>REAL</option></select>
  </label>
  <button onclick="saveSettings()">Guardar</button>
</div>
<script>
async function api(url, options={}) {
  const r = await fetch(url, options);
  const d = await r.json();
  if (!r.ok) throw Error(d.message || "Pedido falhou.");
  return d;
}
async function refresh() {
  try {
    const d = await api("/api/state");
    document.getElementById("state").textContent = JSON.stringify(d, null, 2);
    document.getElementById("message").textContent =
      d.message + (d.mode_warning ? " | " + d.mode_warning : "");
    document.getElementById("step").value = d.settings.step;
    document.getElementById("count").value = d.settings.orders_per_side;
    document.getElementById("qty").value = d.settings.qty;
    document.getElementById("stop").value = d.settings.stop_steps;
    document.getElementById("mode").value = d.settings.mode;
  } catch(e) { document.getElementById("message").textContent = e.message; }
}
async function startBot() {
  try { const d=await api("/api/start",{method:"POST"}); document.getElementById("message").textContent=d.message; }
  catch(e) { document.getElementById("message").textContent=e.message; }
  refresh();
}
async function stopBot() {
  try { const d=await api("/api/stop",{method:"POST"}); document.getElementById("message").textContent=d.message; }
  catch(e) { document.getElementById("message").textContent=e.message; }
  refresh();
}
async function saveSettings() {
  try {
    const body={
      step:document.getElementById("step").value,
      orders_per_side:document.getElementById("count").value,
      qty:document.getElementById("qty").value,
      stop_steps:document.getElementById("stop").value,
      mode:document.getElementById("mode").value
    };
    await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    document.getElementById("message").textContent="Ajustes guardados.";
  } catch(e) { document.getElementById("message").textContent=e.message; }
  refresh();
}
async function diagnose() {
  try {
    const d=await api("/api/diagnostico",{method:"POST"});
    document.getElementById("diagnostic").textContent=JSON.stringify(d.passos,null,2);
  } catch(e) { document.getElementById("diagnostic").textContent=e.message; }
}
refresh();
setInterval(refresh, 2000);
</script>
</body>
</html>"""

@app.before_request
def proteger_painel():
    user = os.environ.get("DASHBOARD_USER", "")
    password = os.environ.get("DASHBOARD_PASSWORD", "")
    if not user or not password:
        return jsonify({"ok": False, "message": "Define DASHBOARD_USER e DASHBOARD_PASSWORD."}), 503

    auth = request.authorization
    valid = (
        auth is not None
        and hmac.compare_digest(auth.username or "", user)
        and hmac.compare_digest(auth.password or "", password)
    )
    if not valid:
        response = make_response("Autenticação necessária.", 401)
        response.headers["WWW-Authenticate"] = 'Basic realm="ND-SCALPING"'
        return response

@app.route("/")
def index():
    return Response(PAGE, mimetype="text/html")

@app.route("/api/state")
def api_state():
    response = jsonify(public_state())
    response.headers["Cache-Control"] = "no-store"
    return response

@app.route("/api/start", methods=["POST"])
def api_start():
    ok, message, code = iniciar_robo()
    return jsonify({"ok": ok, "message": message}), code

@app.route("/api/stop", methods=["POST"])
def api_stop():
    parar_robo()
    return jsonify({"ok": True, "message": "Novas entradas suspensas; posições em papel continuam geridas."})

@app.route("/api/diagnostico", methods=["POST"])
def api_diagnostico():
    return jsonify({"passos": diagnostico()})

@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        with state_lock:
            if state["running"] or any(o["status"] == "ACTIVE" for o in state["orders"]):
                return jsonify({
                    "ok": False,
                    "message": "Pare o bot e aguarde pelo fecho das posições antes de alterar ajustes."
                }), 409
            merged = dict(state["settings"])
            merged.update(data)
            state["settings"] = normalize_settings(merged)
    return jsonify({
        "ok": True,
        "settings": state["settings"],
        "effective_mode": effective_mode(),
        "mode_warning": mode_warning()
    })

if __name__ == "__main__":
    threading.Thread(target=engine_loop, daemon=True).start()
    threading.Thread(target=conta_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
