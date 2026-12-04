# ND-SCALPING V6 - exchange_management.py
# Tudo o que fala com a Bybit (ccxt). Uma unica instancia reutilizada,
# para nao recarregar os mercados a cada segundo.

import os
import threading
import time

import config

try:
    import ccxt
except Exception:
    ccxt = None


_exchange = None
_exchange_lock = threading.Lock()
_api_lock = threading.RLock()
_balance_cache = {"at": 0.0, "value": None}


def clean_float(value, fallback):
    try:
        number = float(value)
    except Exception:
        return fallback
    if number != number or number in (float("inf"), float("-inf")):
        return fallback
    return number


def has_bybit_keys():
    return bool(os.environ.get("BYBIT_API_KEY") and os.environ.get("BYBIT_API_SECRET"))


def get_exchange():
    global _exchange
    if ccxt is None:
        return None
    with _exchange_lock:
        if _exchange is None:
            params = {"enableRateLimit": True, "options": {"defaultType": "swap"}}
            if has_bybit_keys():
                params["apiKey"] = os.environ.get("BYBIT_API_KEY")
                params["secret"] = os.environ.get("BYBIT_API_SECRET")
            _exchange = ccxt.bybit(params)
        return _exchange


def public_price(symbol):
    exchange = get_exchange()
    if exchange is None:
        return None
    try:
        with _api_lock:
            ticker = exchange.fetch_ticker(symbol)
        price = clean_float(ticker.get("last"), 0.0)
        if price > 0:
            return price
    except Exception:
        pass
    return None


def available_balance():
    # Saldo USDT livre. Cache curto: o dashboard pede o estado a cada 0.5s
    # e a Bybit nao pode ser chamada a essa cadencia.
    if not has_bybit_keys():
        return None
    now = time.time()
    if now - _balance_cache["at"] < config.BALANCE_CACHE_SECONDS:
        return _balance_cache["value"]
    exchange = get_exchange()
    if exchange is None:
        return None
    try:
        with _api_lock:
            balance = exchange.fetch_balance()
        value = clean_float(balance.get("USDT", {}).get("free"), 0.0)
    except Exception:
        value = None
    _balance_cache["at"] = now
    _balance_cache["value"] = value
    return value


def fetch_fees(symbol):
    # Taxas reais da conta. Devolve (maker, taker) ou None.
    if not has_bybit_keys():
        return None
    exchange = get_exchange()
    if exchange is None:
        return None
    try:
        with _api_lock:
            fee = exchange.fetch_trading_fee(symbol)
        maker = clean_float(fee.get("maker"), None)
        taker = clean_float(fee.get("taker"), None)
        if maker is None or taker is None:
            return None
        return maker, taker
    except Exception:
        return None


def cancel_all(symbol):
    exchange = get_exchange()
    if exchange is None or not has_bybit_keys():
        return
    try:
        with _api_lock:
            exchange.cancel_all_orders(symbol)
    except Exception:
        pass


def setup_account(symbol, leverage):
    # LONG e SHORT ativos ao mesmo tempo exigem modo hedge (positionIdx 1 e 2).
    # Se a conta ja esta em hedge ou com esta alavancagem, a Bybit devolve
    # erro "not modified": ignorado.
    exchange = get_exchange()
    if exchange is None or not has_bybit_keys():
        return
    with _api_lock:
        try:
            exchange.set_position_mode(True, symbol)
        except Exception:
            pass
        try:
            exchange.set_leverage(leverage, symbol)
        except Exception:
            pass


def _was_filled(exchange, symbol, order):
    filled = order.get("filled")
    if filled:
        return True
    try:
        time.sleep(0.2)
        info = exchange.fetch_order(order.get("id"), symbol)
        return bool(info.get("filled"))
    except Exception:
        # Nao deu para confirmar. Assume preenchida: pior caso e uma ACTIVE
        # sem posicao, que o fecho reduceOnly recusa. O contrario deixaria
        # uma posicao real sem gestao.
        return True


def open_limit(symbol, side, qty, price):
    # Entra a limite, so no instante em que a ordem ativa. IOC: o que nao
    # preencher na hora cancela, nao fica ordem esquecida no livro.
    exchange = get_exchange()
    if exchange is None or not has_bybit_keys():
        return False
    try:
        with _api_lock:
            exchange.load_markets()
            amount = float(exchange.amount_to_precision(symbol, qty))
            limit_price = float(exchange.price_to_precision(symbol, price))
            params = {"positionIdx": 1 if side == "LONG" else 2, "timeInForce": "IOC"}
            order = exchange.create_order(
                symbol, "limit", "buy" if side == "LONG" else "sell", amount, limit_price, params
            )
            return _was_filled(exchange, symbol, order)
    except Exception:
        return False


def close_market(symbol, side, qty):
    # Fecha a mercado. reduceOnly: nunca abre posicao contraria por engano.
    exchange = get_exchange()
    if exchange is None or not has_bybit_keys():
        return False
    try:
        with _api_lock:
            exchange.load_markets()
            amount = float(exchange.amount_to_precision(symbol, qty))
            params = {"positionIdx": 1 if side == "LONG" else 2, "reduceOnly": True}
            exchange.create_order(
                symbol, "market", "sell" if side == "LONG" else "buy", amount, None, params
            )
        return True
    except Exception:
        return False
