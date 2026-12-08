import math
import os
import threading

TICK = 0.1
SYMBOL = "BTC/USDT:USDT"
BYBIT_REST_URL = (
    "https://api.bybit.com/v5/market/tickers"
    "?category=linear&symbol=BTCUSDT"
)

state_lock = threading.RLock()

state = {
    "running": False,
    "closing_only": False,
    "price": None,
    "last_price_at": None,
    "price_source": "",
    "bybit_error": "",
    "message": "Pronto.",
    "settings": {
        "step": 50.0,
        "orders_per_side": 3,
        "qty": 0.001,
        "stop_steps": 6,
        "target_profit": 0.0,
        "gap": 0.0,
        "leverage": 1,
        "mode": "PAPEL",
        "symbol": SYMBOL,
        "initial_paper_balance": 1000.0,
    },
    "orders": [],
    "history": [],
    "realized_profit": 0.0,
    "live_profit": 0.0,
    "taxas_abertura_pagas": 0.0,
    "next_id": 0,
    "last_open": {"LONG": None, "SHORT": None},
    "price_history": [],
}

def clean_float(value, fallback):
    try:
        result = float(value)
        return result if math.isfinite(result) else fallback
    except (TypeError, ValueError):
        return fallback

def round_price(value):
    return round(round(float(value) / TICK) * TICK, 1)

def normalize_settings(raw):
    old = state["settings"]
    result = dict(old)

    step = clean_float(raw.get("step"), old["step"])
    result["step"] = max(round_price(step), TICK)

    try:
        result["orders_per_side"] = max(1, min(10, int(raw.get("orders_per_side", old["orders_per_side"]))))
    except (TypeError, ValueError):
        result["orders_per_side"] = old["orders_per_side"]

    result["qty"] = max(0.0, clean_float(raw.get("qty"), old["qty"]))
    result["target_profit"] = max(0.0, clean_float(raw.get("target_profit"), old["target_profit"]))
    result["gap"] = max(0.0, clean_float(raw.get("gap"), old["gap"]))

    try:
        result["stop_steps"] = max(1, int(raw.get("stop_steps", old["stop_steps"])))
        result["leverage"] = max(1, int(raw.get("leverage", old["leverage"])))
    except (TypeError, ValueError):
        result["stop_steps"] = old["stop_steps"]
        result["leverage"] = old["leverage"]

    mode = str(raw.get("mode", old["mode"])).upper()
    result["mode"] = mode if mode in ("PAPEL", "TESTE", "REAL") else "PAPEL"
    result["symbol"] = SYMBOL
    return result

def chaves():
    return (
        (os.environ.get("BYBIT_API_KEY") or "").strip(),
        (os.environ.get("BYBIT_API_SECRET") or "").strip(),
    )

def effective_mode():
    # A negociação REAL é deliberadamente bloqueada até haver confirmação
    # de preenchimentos e reconciliação de posições implementadas e testadas.
    return "PAPEL" if state["settings"]["mode"] == "REAL" else state["settings"]["mode"]

def mode_warning():
    if state["settings"]["mode"] == "REAL":
        return "REAL bloqueado nesta versão: ordens reais não são enviadas."
    return ""

def gap_atual():
    gap = state["settings"]["gap"]
    return round_price(gap if gap > 0 else state["settings"]["step"] * 0.5)

def stop_distancia():
    return round(state["settings"]["step"] * state["settings"]["stop_steps"], 1)
