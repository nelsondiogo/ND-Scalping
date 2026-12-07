# ND-SCALPING V7 - config.py
# Constantes, estado partilhado e ajustes. Nao faz rede, nao mexe em ordens.
import math
import os
import threading

TICK = 0.1
SYMBOL = "BTC/USDT:USDT"
BYBIT_REST_URL = "https://api.bybit.com/v5/market/tickers?category=linear&symbol=BTCUSDT"
FEE_MAKER = 0.0002   # Bybit futuros 0,02% maker
FEE_TAKER = 0.00055  # Bybit futuros 0,055% taker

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
        "step": 40.0,
        "orders_per_side": 3,
        "qty": 0.001,
        "target_profit": 10.0,
        "leverage": 10,
        "mode": "PAPEL",
        "symbol": SYMBOL,
        "initial_paper_balance": 1000.0,
        "gap": 0.0,         # intervalo entre fecho de uma ativa e ativacao da seguinte (0 = automatico = 40% do passo)
    },
    "realized_profit": 0.0,
    "live_profit": 0.0,
    "taxas_abertura_pagas": 0.0,
    "history": [],
    "orders": [],
    "price_history": [],
    "next_id": 0,
    "last_close": {"LONG": None, "SHORT": None},   # preco do ultimo fecho por lado (intervalo de reentrada)
}
state_lock = threading.Lock()


def clean_float(v, fallback):
    try:
        n = float(v)
    except Exception:
        return fallback
    return n if math.isfinite(n) else fallback


def qtd_por_lado(v):
    # Qtd por lado so inteiro, min 1. Se vier 0.6, forca para 3.
    try:
        n = float(v)
    except Exception:
        return 3
    if not math.isfinite(n) or n < 1:
        return 3
    return int(n)


def round_price(p):
    return round(round(float(p) / TICK) * TICK, 1)


def normalize_settings(raw):
    raw = raw or {}
    s = dict(state["settings"])
    # Passo sempre multiplo do tick (0.1), para a grelha ficar exata: nunca 49.20.
    passo = max(clean_float(raw.get("step"), s["step"]), TICK)
    s["step"] = max(round_price(passo), TICK)
    s["orders_per_side"] = qtd_por_lado(raw.get("orders_per_side", s["orders_per_side"]))
    s["qty"] = max(clean_float(raw.get("qty"), s["qty"]), 0.0)
    s["target_profit"] = max(clean_float(raw.get("target_profit"), s["target_profit"]), 0.0)
    s["leverage"] = max(int(clean_float(raw.get("leverage"), s["leverage"])), 1)
    s["gap"] = max(clean_float(raw.get("gap"), s["gap"]), 0.0)   # 0 = automatico
    modo = str(raw.get("mode", s["mode"])).upper()
    s["mode"] = modo if modo in ("PAPEL", "REAL", "TESTE") else "PAPEL"
    s["symbol"] = SYMBOL
    return s


def gap_atual():
    # Intervalo de reentrada: manual (USDT) ou automatico = 40% do passo.
    # Ex.: passo 50 -> gap auto 20 (dentro da faixa 15-25).
    g = state["settings"]["gap"]
    if g > 0:
        return round_price(g)
    return round_price(state["settings"]["step"] * 0.4)


def chaves():
    # Sem espacos nem quebras de linha: chave colada com espaco no fim e a causa mais comum de "chave invalida".
    return (os.environ.get("BYBIT_API_KEY") or "").strip(), (os.environ.get("BYBIT_API_SECRET") or "").strip()


def has_keys():
    k, s = chaves()
    return bool(k and s)


def effective_mode():
    # Um so modo: guardado = ativo. Unica excecao: REAL sem chaves -> PAPEL, com erro visivel.
    saved = state["settings"]["mode"]
    if saved == "REAL" and not has_keys():
        return "PAPEL"
    return saved


def mode_warning():
    if state["settings"]["mode"] == "REAL" and not has_keys():
        return "Modo guardado: REAL. Sem BYBIT_API_KEY / BYBIT_API_SECRET no Render, a operar em PAPEL por seguranca."
    return ""
