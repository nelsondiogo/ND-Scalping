import time
from config import (
    effective_mode, gap_atual, round_price, state, state_lock, stop_distancia
)
from exchange_management import get_price, current_fees

REENTRADA_TIMEOUT_S = 90

def lucro_passos(entry, price, side, qty):
    return (price - entry) * qty if side == "LONG" else (entry - price) * qty

def net_profit(entry, price, side, qty):
    _, taker = current_fees()
    gross = lucro_passos(entry, price, side, qty)
    closing_fee = abs(price) * qty * taker
    return gross - closing_fee

def _new_order(side, price):
    state["next_id"] += 1
    state["orders"].append({
        "id": state["next_id"],
        "side": side,
        "price": round_price(price),
        "entry": None,
        "qty": state["settings"]["qty"],
        "status": "PENDING",
    })

def _build_grid(price):
    settings = state["settings"]
    step = settings["step"]
    state["orders"] = []
    state["history"] = []
    state["realized_profit"] = 0.0
    state["live_profit"] = 0.0
    state["taxas_abertura_pagas"] = 0.0
    state["last_open"] = {"LONG": None, "SHORT": None}

    first = round_price(price + step / 2)
    for i in range(settings["orders_per_side"]):
        _new_order("LONG", first + step * i)
        _new_order("SHORT", first - step * (i + 1))

    state["running"] = True
    state["closing_only"] = False
    state["message"] = "Bot em modo simulado."

def iniciar_robo():
    if state["settings"]["mode"] == "REAL":
        return False, "REAL bloqueado nesta versão; não são enviadas ordens reais.", 403

    price = get_price()
    if price is None:
        return False, "Sem preço da Bybit: " + (state["bybit_error"] or "sem resposta"), 503

    with state_lock:
        if state["running"]:
            return True, "O bot já está a operar.", 200
        _build_grid(price)
    return True, state["message"], 200

def parar_robo():
    with state_lock:
        active = any(o["status"] == "ACTIVE" for o in state["orders"])
        if active:
            state["closing_only"] = True
            state["running"] = True
            state["message"] = "Sem novas entradas; a simulação continua a gerir as posições abertas."
        else:
            state["running"] = False
            state["closing_only"] = False
            state["message"] = "Bot parado."

def _reentry_allowed(side, price):
    last = state["last_open"].get(side)
    if last is None:
        return True
    last_price, timestamp = last
    return abs(price - last_price) >= gap_atual() or time.time() - timestamp >= REENTRADA_TIMEOUT_S

def _close_order(order, price, reason):
    profit = net_profit(order["entry"], price, order["side"], order["qty"])
    state["realized_profit"] += profit
    state["history"].insert(0, {
        "side": order["side"],
        "entry": order["entry"],
        "exit": round_price(price),
        "profit": round(profit, 6),
        "reason": reason,
        "closed_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
    })
    state["orders"].remove(order)
    state["message"] = f'{order["side"]} simulada fechada ({reason}): {profit:.4f} USDT'

def engine_tick(price=None):
    if price is None:
        price = get_price()
    if price is None:
        return

    with state_lock:
        state["price"] = price
        state["last_price_at"] = time.strftime("%H:%M:%S", time.localtime())
        state["price_history"].append({"t": state["last_price_at"], "price": price})
        state["price_history"] = state["price_history"][-240:]

        active = [o for o in state["orders"] if o["status"] == "ACTIVE"]
        state["live_profit"] = sum(
            net_profit(o["entry"], price, o["side"], o["qty"]) for o in active
        )

        if not state["running"]:
            return

        step = state["settings"]["step"]
        stop = stop_distancia()

        for order in list(active):
            side = order["side"]
            entry = order["entry"]
            gross = lucro_passos(entry, price, side, order["qty"])
            target_hit = price >= entry + step if side == "LONG" else price <= entry - step
            stop_hit = gross <= -stop
            if target_hit or stop_hit:
                _close_order(order, price, "Alvo" if target_hit else "Stop")

        if not state["closing_only"]:
            # Avalia ambos os lados; uma reentrada bloqueada não esconde a outra.
            candidates = []
            for side in ("LONG", "SHORT"):
                pending = [
                    o for o in state["orders"]
                    if o["side"] == side and o["status"] == "PENDING"
                ]
                if not pending:
                    continue
                nearest = (
                    max(pending, key=lambda o: o["price"])
                    if side == "LONG"
                    else min(pending, key=lambda o: o["price"])
                )
                crossed = price >= nearest["price"] if side == "LONG" else price <= nearest["price"]
                if crossed and _reentry_allowed(side, nearest["price"]):
                    candidates.append((abs(price - nearest["price"]), nearest))

            if candidates:
                order = min(candidates, key=lambda item: item[0])[1]
                order["status"] = "ACTIVE"
                order["entry"] = order["price"]
                state["last_open"][order["side"]] = (order["price"], time.time())

        active_left = any(o["status"] == "ACTIVE" for o in state["orders"])
        if state["closing_only"] and not active_left:
            state["running"] = False
            state["closing_only"] = False
            state["message"] = "Posições simuladas fechadas; bot parado."

def engine_loop():
    while True:
        try:
            engine_tick()
        except Exception as exc:
            state["message"] = f"Erro no motor: {type(exc).__name__}: {exc}"[:250]
        time.sleep(1)

def conta_loop():
    while True:
        time.sleep(5)

def public_state():
    with state_lock:
        settings = dict(state["settings"])
        return {
            "running": state["running"],
            "closing_only": state["closing_only"],
            "price": state["price"],
            "last_price_at": state["last_price_at"],
            "price_source": state["price_source"],
            "bybit_error": state["bybit_error"],
            "message": state["message"],
            "settings": settings,
            "effective_mode": effective_mode(),
            "mode_warning": __import__("config").mode_warning(),
            "orders": list(state["orders"]),
            "history": list(state["history"]),
            "realized_profit": round(state["realized_profit"], 6),
            "live_profit": round(state["live_profit"], 6),
            "total_profit": round(state["realized_profit"] + state["live_profit"], 6),
            "balance": None,
        }
