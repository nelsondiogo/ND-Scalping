import json
import time
import urllib.request

from config import BYBIT_REST_URL, state

def get_price():
    try:
        req = urllib.request.Request(
            BYBIT_REST_URL,
            headers={"User-Agent": "ND-SCALPING-V8"}
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))

        rows = (data.get("result") or {}).get("list") or []
        if not rows:
            raise ValueError("A Bybit não devolveu preços.")

        price = float(rows[0].get("lastPrice") or 0)
        if price <= 0:
            raise ValueError("Preço inválido recebido da Bybit.")

        state["bybit_error"] = ""
        state["price_source"] = "Bybit REST"
        return price
    except Exception as exc:
        state["bybit_error"] = f"{type(exc).__name__}: {exc}"[:250]
        return None

def diagnostico():
    price = get_price()
    return [
        {
            "passo": "Preço público Bybit",
            "ok": price is not None,
            "detalhe": str(price) if price is not None else state["bybit_error"],
        },
        {
            "passo": "Negociação REAL",
            "ok": False,
            "detalhe": "Desativada nesta versão; não são enviadas ordens privadas.",
        },
    ]

def get_balance():
    return None

def obter_posicoes():
    return None

def preparar_conta():
    return False, "Negociação REAL desativada nesta versão."

def abrir_posicao(*args, **kwargs):
    return False

def fechar_posicao(*args, **kwargs):
    return False

def current_fees():
    return 0.0002, 0.00055

def saldo_real():
    return None
