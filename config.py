# ND-SCALPING V8.1 - config.py
# Constantes, estado partilhado e ajustes. Nao faz rede, nao mexe em ordens.
import math
import os
import threading

TICK = 0.1
SYMBOL = "BTC/USDT:USDT"
BYBIT_REST_URL = "https://api.bybit.com/v5/market/tickers?category=linear&symbol=BTCUSDT"
FEE_MAKER = 0.0002   # Bybit futuros 0,02% maker
FEE_TAKER = 0.00055  # Bybit futuros 0,055% taker

# Bybit BTCUSDT linear: min order size 0.001 BTC e min notional 100 USDT por ordem.
MIN_NOTIONAL = 100.0

state = {
    "running": False,
    "closing_only": False,
    "entry_price": None,
    "price": None,
    "last_price_at": None,
    "price_source": "",
    "bybit_error": "",      # erro a ler o preco publico
    "conta_error": "",      # erro de ligacao a conta (chaves, saldo, modo hedge, alavancagem)
    "ordem_error": "",      # ultimo erro ao abrir/fechar uma posicao em REAL
    "pos_aviso": "",        # posicao na Bybit diferente da do robo
    "message": "Pronto. Carrega INICIAR para construir o grid ao preco atual.",
    "settings": {
        "step": 50.0,           # distancia entrada -> alvo (e entre grelhas)
        "orders_per_side": 3,
        "qty": 0.001,           # em BTC (REAL: minimo da Bybit = max(0.001, 100/preco) ~ 0.002-0.003)
        "target_profit": 0.0,   # 0 = sem meta (corre ate parar manualmente)
        "leverage": 5,
        "mode": "PAPEL",
        "symbol": SYMBOL,
        "initial_paper_balance": 1000.0,
        "gap": 0.0,             # intervalo minimo entre entradas do mesmo lado (0 = automatico = 50% do passo)
        "stop_steps": 6,        # stop de sangramento: fecha a ativa se a perda bruta passar deste nº de passos
    },
    "realized_profit": 0.0,     # lucro obtido no ciclo atual
    "realized_all": 0.0,        # lucro obtido acumulado em todos os ciclos (nunca zera)
    "live_profit": 0.0,
    "taxas_abertura_pagas": 0.0,
    "history": [],              # fechos do ciclo atual (bate com "Lucro obtido")
    "history_all": 0,           # nº total de fechos desde o arranque
    "orders": [],
    "price_history": [],
    "next_id": 0,
    "last_close": {"LONG": None, "SHORT": None},   # preco do ultimo fecho por lado
    "last_open": {"LONG": None, "SHORT": None},    # (preco, ts) da ultima ativacao por lado (anti-rajada)
}
state_lock = threading.Lock()


def clean_float(v, fallback):
    try:
        n = float(v)
    except Exception:
        return fallback
    return n if math.isfinite(n) else fallback


def qtd_por_lado(v):
    try:
        n = float(v)
    except Exception:
        return 3
    if not math.isfinite(n) or n < 1:
        return 3
    return min(int(n), 10)


def round_price(p):
    return round(round(float(p) / TICK) * TICK, 1)


def normalize_settings(raw):
    raw = raw or {}
    s = dict(state["settings"])
    passo = max(clean_float(raw.get("step"), s["step"]), TICK)
    s["step"] = max(round_price(passo), TICK)
    s["orders_per_side"] = qtd_por_lado(raw.get("orders_per_side", s["orders_per_side"]))
    s["qty"] = max(clean_float(raw.get("qty"), s["qty"]), 0.0)
    s["target_profit"] = max(clean_float(raw.get("target_profit"), s["target_profit"]), 0.0)
    s["leverage"] = max(int(clean_float(raw.get("leverage"), s["leverage"])), 1)
    s["gap"] = max(clean_float(raw.get("gap"), s["gap"]), 0.0)
    s["stop_steps"] = max(int(clean_float(raw.get("stop_steps"), s["stop_steps"])), 1)
    modo = str(raw.get("mode", s["mode"])).upper()
    s["mode"] = modo if modo in ("PAPEL", "REAL", "TESTE") else "PAPEL"
    s["symbol"] = SYMBOL
    return s


def gap_atual():
    # Distancia minima entre entradas consecutivas do mesmo lado (anti-rajada).
    # 0 = automatico = 50% do passo. Timeout de seguranca aplicado noutro lado
    # garante que um lado NUNCA fica congelado por causa disto.
    g = state["settings"]["gap"]
    if g > 0:
        return round_price(g)
    return round_price(state["settings"]["step"] * 0.5)


def stop_distancia():
    # Perda maxima bruta (USDT) por ativa antes do stop de sangramento.
    s = state["settings"]
    return round(s["step"] * s["stop_steps"], 1)


def chaves():
    return (os.environ.get("BYBIT_API_KEY") or "").strip(), (os.environ.get("BYBIT_API_SECRET") or "").strip()


def has_keys():
    k, s = chaves()
    return bool(k and s)


def effective_mode():
    saved = state["settings"]["mode"]
    if saved == "REAL" and not has_keys():
        return "PAPEL"
    return saved


def mode_warning():
    if state["settings"]["mode"] == "REAL" and not has_keys():
        return "Modo guardado: REAL. Sem BYBIT_API_KEY / BYBIT_API_SECRET no Render, a operar em PAPEL por seguranca."
    return ""
