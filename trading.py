# ND-SCALPING V6 - trading.py
# Motor do grid. Regra central: nenhum preco fixo no codigo.
# A entrada e o preco atual quando se carrega INICIAR.
# Passo, ordens por lado, qty, lucro meta e leverage vem de Ajustes.

import math
import threading
import time

import config
import exchange_management as exch


def clean_int(value, fallback):
    try:
        number = float(value)
    except Exception:
        return fallback
    if not math.isfinite(number):
        return fallback
    return int(number)


def clean_float(value, fallback):
    try:
        number = float(value)
    except Exception:
        return fallback
    if not math.isfinite(number):
        return fallback
    return number


def normalize_orders_per_side(value):
    # A quantidade por lado e sempre um inteiro.
    # Se vier 0.6, 0 ou outro valor invalido, forca para 3.
    try:
        number = float(value)
    except Exception:
        return 3
    if not math.isfinite(number) or number < 1:
        return 3
    return int(number)


def normalize_settings(raw):
    raw = raw or {}
    settings = dict(config.DEFAULT_SETTINGS)
    settings["step"] = max(clean_float(raw.get("step"), settings["step"]), 0.1)
    settings["orders_per_side"] = normalize_orders_per_side(raw.get("orders_per_side"))
    settings["qty"] = max(clean_float(raw.get("qty"), settings["qty"]), 0.0)
    settings["target_profit"] = max(clean_float(raw.get("target_profit"), settings["target_profit"]), 0.0)
    settings["leverage"] = max(clean_int(raw.get("leverage"), settings["leverage"]), 1)
    mode = str(raw.get("mode", settings["mode"])).upper()
    # O modo guardado e exatamente o modo recebido em Ajustes.
    # Nunca e reescrito aqui nem noutro sitio sem passar por Guardar.
    settings["mode"] = "REAL" if mode == "REAL" else "PAPEL"
    symbol = str(raw.get("symbol", settings["symbol"])).strip() or settings["symbol"]
    settings["symbol"] = symbol
    settings["initial_paper_balance"] = max(
        clean_float(raw.get("initial_paper_balance"), settings["initial_paper_balance"]), 0.0
    )
    return settings


state = {
    "running": False,
    "closing_only": False,
    "entry_price": None,
    "price": None,
    "previous_price": None,
    "last_price_at": None,
    "message": "Pronto. Carrega INICIAR para construir o grid ao preco atual.",
    "settings": normalize_settings({}),
    "fees": {"maker": config.MAKER_FEE, "taker": config.TAKER_FEE},
    "paper_balance": config.DEFAULT_SETTINGS["initial_paper_balance"],
    "realized_profit": 0.0,
    "live_profit": 0.0,
    "history": [],
    "orders": [],
    "price_history": [],
}

state_lock = threading.Lock()
order_counter = [0]


def next_order_id():
    order_counter[0] += 1
    return order_counter[0]


def effective_mode():
    # Modo efetivo: a escolha guardada em Ajustes, exceto quando e REAL
    # sem chaves no Render. Nesse caso opera em PAPEL por seguranca,
    # mas a escolha guardada (settings["mode"]) nao e apagada nem alterada.
    saved = state["settings"]["mode"]
    if saved == "REAL" and not exch.has_bybit_keys():
        return "PAPEL"
    return saved


def mode_warning():
    if state["settings"]["mode"] == "REAL" and not exch.has_bybit_keys():
        return "Modo guardado: REAL. Sem BYBIT_API_KEY / BYBIT_API_SECRET no Render, a operar em PAPEL por seguranca."
    return ""


def get_price():
    # Tenta sempre, mesmo parado. Nunca fica a 0.
    # Se a Bybit falhar, mantem o ultimo preco valido.
    price = exch.public_price(state["settings"]["symbol"])
    if price is None:
        return state["price"]
    return price


def round_price(price):
    return round(float(price), 2)


def net_profit(entry, exit_price, side, qty):
    # Taxas conforme a Bybit: entrada a limite (maker), saida a mercado (taker).
    gross = (exit_price - entry) * qty if side == "LONG" else (entry - exit_price) * qty
    entry_fee = abs(entry) * qty * state["fees"]["maker"]
    exit_fee = abs(exit_price) * qty * state["fees"]["taker"]
    return gross - entry_fee - exit_fee


def active_order(side):
    for order in state["orders"]:
        if order["side"] == side and order["status"] == "ACTIVE":
            return order
    return None


def pending_orders(side):
    rows = [o for o in state["orders"] if o["side"] == side and o["status"] == "PENDING"]
    if side == "LONG":
        rows.sort(key=lambda o: o["price"])
    else:
        rows.sort(key=lambda o: o["price"], reverse=True)
    return rows


def conta_por_lado(side):
    # Total por lado = PENDING + ACTIVE. Nunca so PENDING.
    return len([o for o in state["orders"] if o["side"] == side])


def new_pending(side, price):
    return {
        "id": next_order_id(),
        "side": side,
        "price": round_price(price),
        "qty": state["settings"]["qty"],
        "status": "PENDING",
        "entry": None,
        "trailing_armed": False,
        "best_price": None,
        "target_price": None,
        "trailing_price": None,
    }


def build_grid(entry_price):
    settings = state["settings"]
    step = settings["step"]
    count = settings["orders_per_side"]
    orders = []
    for index in range(1, count + 1):
        orders.append(new_pending("LONG", entry_price + step * index))
        orders.append(new_pending("SHORT", entry_price - step * index))
    return orders


def nasce_nova(side):
    # So nasce 1, e so se total (PENDING + ACTIVE) < QTD_POR_LADO.
    # Quando uma ACTIVE esta aberta, total = QTD, logo nao nasce nada:
    # fica 1 ACTIVE + (QTD - 1) PENDING. So nasce 1 quando a ACTIVE
    # fechar, para voltar a ter QTD PENDING. Nunca 4 quando QTD = 3.
    settings = state["settings"]
    step = settings["step"]
    if conta_por_lado(side) >= settings["orders_per_side"]:
        return
    rows = [o for o in state["orders"] if o["side"] == side]
    if not rows:
        base = state["entry_price"] if state["entry_price"] is not None else state["price"]
        if base is None:
            return
        price = base + step if side == "LONG" else base - step
        state["orders"].append(new_pending(side, price))
        return
    # Nasce 1 atras da ultima da fila, a passo da ultima, para repor.
    if side == "LONG":
        last = max(o["price"] for o in rows)
        state["orders"].append(new_pending(side, last + step))
    else:
        last = min(o["price"] for o in rows)
        state["orders"].append(new_pending(side, last - step))


def follow_pending(price, previous_price):
    # Preco sobe: LONG esperam, SHORT seguem a subir.
    # Preco desce: SHORT esperam, LONG seguem a descer.
    # As pendentes nunca mudam o preco sozinhas: seguem o preco atual a passo.
    if previous_price is None or price == previous_price:
        return
    step = state["settings"]["step"]
    if price > previous_price:
        shorts = pending_orders("SHORT")
        for index, order in enumerate(shorts):
            order["price"] = round_price(price - step * (index + 1))
    else:
        longs = pending_orders("LONG")
        for index, order in enumerate(longs):
            order["price"] = round_price(price + step * (index + 1))


def farthest_pending_close_on_opposite_close(closed_side, closed_activation_price):
    # Quando a SHORT fecha, a LONG mais distante fecha e nasce onde a SHORT ativou.
    # Enquanto a SHORT esta ativa e nao fechou, a LONG distante espera, nao fecha.
    # O mesmo ao contrario para a SHORT distante quando a LONG fecha.
    opposite = "LONG" if closed_side == "SHORT" else "SHORT"
    pendings = pending_orders(opposite)
    if not pendings:
        return
    farthest = pendings[-1]
    state["orders"] = [o for o in state["orders"] if o["id"] != farthest["id"]]
    new_price = round_price(closed_activation_price)
    existing = {o["price"] for o in state["orders"] if o["side"] == opposite}
    step = state["settings"]["step"]
    while new_price in existing:
        if opposite == "LONG":
            new_price = round_price(new_price + step)
        else:
            new_price = round_price(new_price - step)
    state["orders"].append(new_pending(opposite, new_price))


def trailing_prices(order, price):
    step = state["settings"]["step"]
    entry = order["entry"]
    if entry is None:
        return None, None
    tick = config.TICK_SIZE
    if order["side"] == "LONG":
        target = entry + step
        arm = entry + step * config.TRAILING_ARM_FRACTION
        if price >= arm:
            order["trailing_armed"] = True
            order["best_price"] = price if order["best_price"] is None else max(order["best_price"], price)
        if order["trailing_armed"] and order["best_price"] is not None:
            return target, order["best_price"] - tick
    else:
        target = entry - step
        arm = entry - step * config.TRAILING_ARM_FRACTION
        if price <= arm:
            order["trailing_armed"] = True
            order["best_price"] = price if order["best_price"] is None else min(order["best_price"], price)
        if order["trailing_armed"] and order["best_price"] is not None:
            return target, order["best_price"] + tick
    return target, None


def open_in_real(order):
    # Em REAL a ordem so entra na Bybit no instante em que ativa. Em PAPEL simula.
    if effective_mode() != "REAL":
        return True
    return exch.open_limit(state["settings"]["symbol"], order["side"], order["qty"], order["price"])


def close_in_real(order):
    # Em REAL envia ordem MARKET (reduceOnly). Em PAPEL simula.
    if effective_mode() != "REAL":
        return True
    return exch.close_market(state["settings"]["symbol"], order["side"], order["qty"])


def close_active(order, price, reason):
    settings = state["settings"]
    qty = order["qty"]
    profit = net_profit(order["entry"], price, order["side"], qty)
    target, trailing = trailing_prices(order, price)
    state["orders"] = [o for o in state["orders"] if o["id"] != order["id"]]
    state["realized_profit"] = round(state["realized_profit"] + profit, 6)
    if effective_mode() == "PAPEL":
        state["paper_balance"] = round(settings["initial_paper_balance"] + state["realized_profit"], 6)
    state["history"].insert(0, {
        "id": order["id"],
        "side": order["side"],
        "entry": order["entry"],
        "exit": round_price(price),
        "qty": qty,
        "profit": round(profit, 6),
        "target": None if target is None else round_price(target),
        "trailing": None if trailing is None else round_price(trailing),
        "reason": reason,
        "closed_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
    })
    # A ACTIVE fechou: repoe 1 do mesmo lado para voltar a QTD PENDING.
    # A troca da mais distante do lado oposto (abaixo) nao aumenta o total:
    # fecha 1 e nasce 1 no lugar.
    nasce_nova(order["side"])
    farthest_pending_close_on_opposite_close(order["side"], order["entry"])
    state["message"] = order["side"] + " fechada a mercado: " + reason


def try_activate(price):
    for side in ("LONG", "SHORT"):
        pendings = pending_orders(side)
        if not pendings:
            continue
        nearest = pendings[0]
        reached = price >= nearest["price"] if side == "LONG" else price <= nearest["price"]
        if not reached:
            continue
        existing = active_order(side)
        if existing is not None:
            # Trava por direcao: maximo 1 ACTIVE LONG + 1 ACTIVE SHORT.
            # Se a anterior ainda esta aberta, fecha a anterior na hora nesse preco
            # com lucro liquido > 0, so depois ativa a seguinte.
            profit = net_profit(existing["entry"], price, side, existing["qty"])
            if profit <= 0:
                continue
            if not close_in_real(existing):
                continue
            close_active(existing, price, "Nova ativacao na mesma direcao")
        if not open_in_real(nearest):
            state["message"] = "REAL: a Bybit recusou a entrada " + side + ". Fica pendente, tenta no proximo preco."
            continue
        nearest["status"] = "ACTIVE"
        nearest["entry"] = nearest["price"]
        nearest["best_price"] = nearest["price"]
        # Quando uma ativa, nao nasce nada. Fica 1 ACTIVE + (QTD-1) PENDING.
        # So nasce 1 quando a ACTIVE fechar (em close_active).


def update_trailing_and_close(price):
    # Trava: arma a 70% do passo. Depois de armada, guarda melhor preco,
    # recuou 1 tick do melhor, fecha a mercado no milissegundo.
    # So fecha se lucro liquido > 0 depois das taxas. Nunca fecha no negativo.
    for side in ("LONG", "SHORT"):
        order = active_order(side)
        if order is None:
            continue
        target, trailing = trailing_prices(order, price)
        order["target_price"] = target
        order["trailing_price"] = trailing
        should_close = False
        if trailing is not None:
            if side == "LONG" and price <= trailing:
                should_close = True
            if side == "SHORT" and price >= trailing:
                should_close = True
        if should_close:
            profit = net_profit(order["entry"], price, side, order["qty"])
            if profit > 0:
                if close_in_real(order):
                    close_active(order, price, "Trava")


def refresh_live_profit(price):
    live = 0.0
    for order in state["orders"]:
        if order["status"] == "ACTIVE" and order["entry"] is not None:
            live += net_profit(order["entry"], price, order["side"], order["qty"])
    state["live_profit"] = round(live, 6)


def check_target(price):
    settings = state["settings"]
    total = state["realized_profit"] + state["live_profit"]
    if total >= settings["target_profit"] and settings["target_profit"] > 0:
        if not state["closing_only"]:
            state["closing_only"] = True
            state["message"] = "Meta atingida. Modo FECHAR SO: nao abre mais, nao ativa mais."
    if state["closing_only"] and active_order("LONG") is None and active_order("SHORT") is None:
        state["running"] = False
        state["closing_only"] = False
        state["message"] = "Meta atingida. Ciclo parado sozinho."


def enforce_hard_cap():
    # Teto duro: nunca mais que QTD_POR_LADO por lado, contando PENDING + ACTIVE.
    settings = state["settings"]
    for side in ("LONG", "SHORT"):
        rows = [o for o in state["orders"] if o["side"] == side]
        if len(rows) <= settings["orders_per_side"]:
            continue
        pendings = pending_orders(side)
        while len(rows) > settings["orders_per_side"] and pendings:
            farthest = pendings.pop()
            state["orders"] = [o for o in state["orders"] if o["id"] != farthest["id"]]
            rows = [o for o in state["orders"] if o["side"] == side]


def process_price(price):
    with state_lock:
        previous = state["price"]
        state["previous_price"] = previous
        state["price"] = price
        state["last_price_at"] = time.strftime("%H:%M:%S", time.localtime())
        state["price_history"].append({"t": state["last_price_at"], "price": price})
        state["price_history"] = state["price_history"][-240:]
        refresh_live_profit(price)
        if not state["running"]:
            return
        if state["closing_only"]:
            update_trailing_and_close(price)
            refresh_live_profit(price)
            check_target(price)
            return
        follow_pending(price, previous)
        update_trailing_and_close(price)
        try_activate(price)
        refresh_live_profit(price)
        enforce_hard_cap()
        check_target(price)


def engine_tick():
    # O preco vai buscar-se fora do lock, para PARAR / Guardar nao esperarem pela rede.
    price = get_price()
    if price is None:
        return
    process_price(price)


def engine_loop():
    while True:
        try:
            engine_tick()
        except Exception:
            pass
        time.sleep(config.PRICE_POLL_SECONDS)


def start_cycle():
    if state["running"]:
        return True, "Ja esta a operar."
    # Primeiro vai buscar preco, tenta 3 vezes, depois constroi grid.
    price = None
    for _ in range(3):
        price = get_price()
        if price is not None and price > 0:
            break
        time.sleep(config.PRICE_POLL_SECONDS)
    if price is None or price <= 0:
        return False, "Sem preco da Bybit. Tenta outra vez."
    fees = {"maker": config.MAKER_FEE, "taker": config.TAKER_FEE}
    if effective_mode() == "REAL":
        symbol = state["settings"]["symbol"]
        # Cancela limites BTC em REAL no INICIAR, ajusta hedge e alavancagem.
        exch.cancel_all(symbol)
        exch.setup_account(symbol, state["settings"]["leverage"])
        real_fees = exch.fetch_fees(symbol)
        if real_fees is not None:
            fees = {"maker": real_fees[0], "taker": real_fees[1]}
    with state_lock:
        if state["running"]:
            return True, "Ja esta a operar."
        state["fees"] = fees
        state["entry_price"] = price
        state["price"] = price
        state["previous_price"] = price
        state["orders"] = build_grid(price)
        state["history"] = []
        state["realized_profit"] = 0.0
        state["live_profit"] = 0.0
        state["paper_balance"] = state["settings"]["initial_paper_balance"]
        state["running"] = True
        state["closing_only"] = False
        state["message"] = "Grid construido a entrada = preco atual. A operar."
        return True, state["message"]


def stop_cycle():
    with state_lock:
        state["running"] = False
        state["closing_only"] = False
        state["message"] = "Parado."
        return True, "Parado."


def update_settings(data):
    with state_lock:
        merged = dict(state["settings"])
        merged.update(data)
        # Guarda exatamente o modo recebido em Ajustes.
        state["settings"] = normalize_settings(merged)
        return settings_payload()


def settings_payload():
    return {
        "settings": state["settings"],
        "saved_mode": state["settings"]["mode"],
        "effective_mode": effective_mode(),
        "mode_warning": mode_warning(),
    }


def public_state():
    settings = state["settings"]
    balance = state["paper_balance"]
    if effective_mode() == "REAL":
        real = exch.available_balance()
        if real is not None:
            balance = real
    total = round(state["realized_profit"] + state["live_profit"], 6)
    return {
        "running": state["running"],
        "closing_only": state["closing_only"],
        "price": state["price"],
        "last_price_at": state["last_price_at"],
        "entry_price": state["entry_price"],
        "message": state["message"],
        "settings": settings,
        "saved_mode": settings["mode"],
        "effective_mode": effective_mode(),
        "mode_warning": mode_warning(),
        "balance": balance,
        "realized_profit": state["realized_profit"],
        "live_profit": state["live_profit"],
        "total_profit": total,
        "orders": state["orders"],
        "open": [o for o in state["orders"] if o["status"] == "ACTIVE"],
        "history": state["history"],
        "price_history": state["price_history"],
    }
