# ND-SCALPING V6 - exchange_management.py
# Tudo o que fala com a Bybit: preco, taxas, saldo, abrir e fechar posicao.
# Preco: API publica REST primeiro (sem chaves, sem ccxt), ccxt depois, ultimo valido se falharem.
import json
import time
import urllib.request

from config import (BYBIT_REST_URL, FEE_MAKER, FEE_TAKER, clean_float, effective_mode,
                    state)

try:
    import ccxt
except Exception:
    ccxt = None

import os

_EXCHANGE = None
_FEES = {"maker": FEE_MAKER, "taker": FEE_TAKER, "at": 0.0}
_BALANCE = {"value": None, "at": 0.0}


def get_exchange():
    global _EXCHANGE
    if _EXCHANGE is not None:
        return _EXCHANGE
    if ccxt is None:
        return None
    try:
        _EXCHANGE = ccxt.bybit({
            "apiKey": os.environ.get("BYBIT_API_KEY", ""),
            "secret": os.environ.get("BYBIT_API_SECRET", ""),
            "enableRateLimit": True,
            "options": {"defaultType": "swap"},
        })
        try:
            _EXCHANGE.load_markets()
        except Exception:
            pass
    except Exception as e:
        state["bybit_error"] = "ccxt: " + str(e)[:200]
        return None
    return _EXCHANGE


def fetch_bybit_rest():
    try:
        req = urllib.request.Request(BYBIT_REST_URL, headers={"User-Agent": "ND-SCALPING-V6"})
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
        rows = (data.get("result") or {}).get("list") or []
        if rows:
            v = clean_float(rows[0].get("lastPrice"), 0.0)
            if v > 0:
                return v
    except Exception as e:
        state["bybit_error"] = "REST Bybit: " + str(e)[:200]
    return None


def fetch_bybit_ccxt():
    ex = get_exchange()
    if ex is None:
        return None
    try:
        t = ex.fetch_ticker(state["settings"]["symbol"])
        v = clean_float(t.get("last"), 0.0)
        if v > 0:
            return v
    except Exception as e:
        state["bybit_error"] = "ccxt ticker: " + str(e)[:200]
    return None


def get_price():
    # UMA leitura por volta. Nunca devolve 0: se falhar tudo, fica o ultimo preco valido.
    v = fetch_bybit_rest()
    if v:
        state["price_source"] = "Bybit REST"
        state["bybit_error"] = ""
        return v
    v = fetch_bybit_ccxt()
    if v:
        state["price_source"] = "Bybit ccxt"
        state["bybit_error"] = ""
        return v
    state["price_source"] = "ultimo preco valido"
    return state["price"]


def current_fees():
    # PAPEL/TESTE: taxas padrao da Bybit. REAL: le as taxas reais (cache de 60s).
    if effective_mode() != "REAL":
        return FEE_MAKER, FEE_TAKER
    if time.time() - _FEES["at"] >= 60.0:
        _FEES["at"] = time.time()
        ex = get_exchange()
        if ex is not None:
            try:
                d = ex.fetch_trading_fee(state["settings"]["symbol"])
                if clean_float(d.get("maker"), 0) > 0:
                    _FEES["maker"] = clean_float(d.get("maker"), _FEES["maker"])
                if clean_float(d.get("taker"), 0) > 0:
                    _FEES["taker"] = clean_float(d.get("taker"), _FEES["taker"])
            except Exception:
                pass
    return _FEES["maker"], _FEES["taker"]


def get_balance():
    # Saldo real (USDT livre) em REAL. Devolve None se ainda nao conseguiu ler.
    if time.time() - _BALANCE["at"] >= 5.0:
        _BALANCE["at"] = time.time()
        ex = get_exchange()
        if ex is not None:
            try:
                b = ex.fetch_balance()
                _BALANCE["value"] = float((b.get("USDT") or {}).get("free") or 0)
            except Exception:
                pass
    return _BALANCE["value"]


def preparar_conta():
    # Antes de iniciar em REAL: hedge mode, alavancagem, cancelar ordens antigas.
    if effective_mode() != "REAL":
        return
    s = state["settings"]
    ex = get_exchange()
    if ex is None:
        return
    try:
        try:
            ex.set_position_mode(True, s["symbol"])
        except Exception:
            pass
        try:
            ex.set_leverage(s["leverage"], s["symbol"])
        except Exception:
            pass
        ex.cancel_all_orders(s["symbol"])
    except Exception:
        pass


def abrir_posicao(lado, qty, preco):
    # So as ativas entram na Bybit: entra a limite (IOC). True se o pedido foi enviado.
    ex = get_exchange()
    if ex is None:
        return False
    try:
        ex.create_limit_order(state["settings"]["symbol"], "buy" if lado == "LONG" else "sell", qty,
                              preco, {"timeInForce": "IOC", "reduceOnly": False})
        return True
    except Exception:
        return False


def fechar_posicao(lado, qty):
    # Fecha a mercado, reduceOnly. True se o pedido foi enviado.
    ex = get_exchange()
    if ex is None:
        return False
    try:
        ex.create_market_order(state["settings"]["symbol"], "sell" if lado == "LONG" else "buy", qty,
                               {"reduceOnly": True})
        return True
    except Exception:
        return False
