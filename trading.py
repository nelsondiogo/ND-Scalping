# ND-SCALPING V6 - trading.py
# Regra Geral. So 3 funcoes mexem nas ordens: nascer_atras, mover_pendentes, ativar_fechar.
# Ordem de cada volta: 1) ler preco, 2) fechar, 3) ativar, 4) nascer, 5) so depois mover.
# ATIVAR: uma ativa por lado. Se a LONG ativou e nao fechou (alvo ou trava) e o preco recua ate a SHORT,
#   a SHORT ativa para lucrar na reversao (e ao contrario). LONG e SHORT estao sempre a 1 passo,
#   por isso nunca ficam duas a sangrar.
# PASSO: todas as ordens ficam numa grelha exata (multiplos do passo a partir da primeira).
#   - nova PENDING nasce da ultima do mesmo lado, a passo exato.
#   - pendente anda a partir do PROPRIO preco, 1 passo de cada vez, nunca a partir do preco atual.
#   - LONG e SHORT ficam sempre a 1 passo (ou multiplo) uma da outra, nunca a menos.
# FECHAR: ao passar o alvo (entrada +/- passo) fecha com lucro; antes do alvo fecha pela trava
#   (arma com lucro >= 0, guarda o melhor preco, recuou 1 tick fecha a mercado).
# LUCRO: vivo = passos a favor - taxa de fecho. Taxa de abertura ja foi paga ao ativar.
#   total = obtido + vivo - taxas de abertura. Saldo PAPEL = 1000 + total. Uma so formula.
import time

from config import (TICK, effective_mode, mode_warning, round_price, state, state_lock)
from exchange_management import (abrir_posicao, current_fees, fechar_posicao, get_balance,
                                 get_price, preparar_conta)


# ---------------------------------------------------------------- calculos

def lucro_passos(entry, preco, lado, qty):
    return (preco - entry) * qty if lado == "LONG" else (entry - preco) * qty


def taxa_fechamento(preco, qty):
    _m, taker = current_fees()
    return abs(preco) * qty * taker


def net_profit(entry, preco, lado, qty):
    # Lucro vivo / trava = lucro_passos - taxa_fechamento. Nunca - (abertura + fechamento).
    return lucro_passos(entry, preco, lado, qty) - taxa_fechamento(preco, qty)


def calc_vivo(preco):
    vivo = 0.0
    for o in state["orders"]:
        if o["status"] == "ACTIVE" and o.get("entry") is not None:
            vivo += net_profit(o["entry"], preco, o["side"], o["qty"])
    return round(vivo, 6)


def lucro_total():
    return round(state["realized_profit"] + state["live_profit"] - state["taxas_abertura_pagas"], 6)


def saldo_papel():
    return round(state["settings"]["initial_paper_balance"] + lucro_total(), 6)


# ---------------------------------------------------------------- grelha

def preco_da(o):
    return o["entry"] if o["status"] == "ACTIVE" and o.get("entry") is not None else o["price"]


def existe(lado, preco):
    for o in state["orders"]:
        if o["side"] == lado and round_price(preco_da(o)) == round_price(preco):
            return True
    return False


def existe_oposto(lado, preco):
    return existe("SHORT" if lado == "LONG" else "LONG", preco)


def oposto_mais_proximo(lado):
    # Preco da ordem do outro lado que esta mais perto (pendente ou ativa).
    oposto = [preco_da(o) for o in state["orders"] if o["side"] != lado]
    if not oposto:
        return None
    return max(oposto) if lado == "LONG" else min(oposto)


def afasta(lado, preco):
    # Se o proprio lado ou o oposto ja esta la, afasta 1 passo. Nunca mesmo preco, nunca cruza.
    passo = state["settings"]["step"]
    novo = round_price(preco)
    for _ in range(20):
        if not existe(lado, novo) and not existe_oposto(lado, novo):
            return novo
        novo = round_price(novo + passo) if lado == "LONG" else round_price(novo - passo)
    return novo


def nova_pendente(lado, preco):
    state["next_id"] += 1
    state["orders"].append({
        "id": state["next_id"], "side": lado, "price": round_price(preco),
        "qty": state["settings"]["qty"], "status": "PENDING", "entry": None,
        "trailing_armed": False, "best_price": None, "target_price": None,
        "trailing_price": None, "taxa_abertura": 0.0, "taxa_abertura_paga": False,
    })


def nascer_atras(lado):
    # Nasce 1 atras da fila, a passo exato da ultima do mesmo lado. So 1. So se total < Qtd por lado.
    s = state["settings"]
    passo = s["step"]
    rows = [o for o in state["orders"] if o["side"] == lado]
    if len(rows) >= s["orders_per_side"]:
        return
    if rows:
        ultimo = max(preco_da(o) for o in rows) if lado == "LONG" else min(preco_da(o) for o in rows)
        novo = ultimo + passo if lado == "LONG" else ultimo - passo
    else:
        # Lado ficou vazio (Qtd por lado = 1): nasce a 1 passo da oposta, sempre do lado certo do preco.
        preco = state["price"]
        opp = oposto_mais_proximo(lado)
        if opp is not None:
            novo = opp + passo if lado == "LONG" else opp - passo
        elif preco is not None:
            novo = preco + passo / 2 if lado == "LONG" else preco - passo / 2
        else:
            return
        if preco is not None:
            for _ in range(1000):
                if (lado == "LONG" and novo > preco) or (lado == "SHORT" and novo < preco):
                    break
                novo = novo + passo if lado == "LONG" else novo - passo
    nova_pendente(lado, afasta(lado, novo))


def seguir(lado, preco):
    # PENDING so para se o preco vier na sua direcao. Caso contrario segue, sem parar, ao passo.
    # Anda a fila toda 1 passo de cada vez, a partir do PROPRIO preco de cada ordem.
    # So anda se: continua do lado certo do preco, fica a >= 1 passo da oposta, o lugar esta livre.
    # LONG segue para baixo (preco desce). SHORT segue para cima (preco sobe).
    passo = state["settings"]["step"]
    for _ in range(500):
        pend = [o for o in state["orders"] if o["side"] == lado and o["status"] == "PENDING"]
        if not pend:
            return
        # A da frente e a mais perto do preco: LONG a mais baixa, SHORT a mais alta.
        pend.sort(key=lambda o: o["price"], reverse=(lado == "SHORT"))
        frente = pend[0]
        novo = round_price(frente["price"] - passo) if lado == "LONG" else round_price(frente["price"] + passo)
        if lado == "LONG" and not novo > preco:
            return
        if lado == "SHORT" and not novo < preco:
            return
        opp = oposto_mais_proximo(lado)
        if opp is not None:
            dist = novo - opp if lado == "LONG" else opp - novo
            if dist < passo - 1e-6:
                return
        if existe(lado, novo):
            return
        for o in pend:
            alvo = round_price(o["price"] - passo) if lado == "LONG" else round_price(o["price"] + passo)
            if not existe(lado, alvo):
                o["price"] = alvo


def mover_pendentes(preco):
    if preco is None or state["settings"]["step"] <= 0:
        return
    seguir("LONG", preco)
    seguir("SHORT", preco)


# ---------------------------------------------------------------- fechar e ativar

def fechar_ativa(o, preco, motivo):
    # Ao fechar paga taxa, fecha com lucro. Ponto. A taxa de fecho ja esta dentro de net_profit().
    lucro = net_profit(o["entry"], preco, o["side"], o["qty"])
    taxa_fecho = taxa_fechamento(preco, o["qty"])
    passo = state["settings"]["step"]
    alvo = round_price(o["entry"] + passo) if o["side"] == "LONG" else round_price(o["entry"] - passo)
    trava = o.get("trailing_price")
    state["orders"] = [x for x in state["orders"] if x["id"] != o["id"]]
    state["realized_profit"] = round(state["realized_profit"] + lucro, 6)
    state["history"].insert(0, {
        "id": o["id"], "side": o["side"], "entry": o["entry"], "exit": round_price(preco),
        "qty": o["qty"], "profit": round(lucro, 6), "taxa_abertura": round(o.get("taxa_abertura", 0.0), 6),
        "taxa_fechamento": round(taxa_fecho, 6), "target": alvo, "trailing": trava, "reason": motivo,
        "closed_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
    })
    state["message"] = o["side"] + " fechada a mercado: " + motivo
    nascer_atras(o["side"])


def ativar_fechar(preco):
    # Primeiro fecha, depois ativa, na mesma volta, com o mesmo preco. Repete ate estabilizar.
    s = state["settings"]
    for _ in range(10):
        mudou = False
        # 1) FECHAR: alvo ou trava.
        for o in list(state["orders"]):
            if o["status"] != "ACTIVE" or o.get("entry") is None:
                continue
            lado = o["side"]
            lucro = net_profit(o["entry"], preco, lado, o["qty"])
            alvo = round_price(o["entry"] + s["step"]) if lado == "LONG" else round_price(o["entry"] - s["step"])
            o["target_price"] = alvo
            if lucro >= 0:
                o["trailing_armed"] = True
                if o.get("best_price") is None:
                    o["best_price"] = preco
                else:
                    o["best_price"] = max(o["best_price"], preco) if lado == "LONG" else min(o["best_price"], preco)
            trava = None
            if o["trailing_armed"] and o.get("best_price") is not None:
                trava = round_price(o["best_price"] - TICK) if lado == "LONG" else round_price(o["best_price"] + TICK)
                o["trailing_price"] = trava
            passou_alvo = preco >= alvo if lado == "LONG" else preco <= alvo
            bateu_trava = trava is not None and (preco <= trava if lado == "LONG" else preco >= trava)
            # Fecha com lucro. Ativa que nao da lucro fica parada a sangrar, nao fecha no negativo.
            if lucro <= 0 or not (passou_alvo or bateu_trava):
                continue
            if effective_mode() == "REAL" and not fechar_posicao(lado, o["qty"]):
                continue
            fechar_ativa(o, preco, "Alvo" if passou_alvo else "Trava")
            mudou = True
            break
        if mudou:
            continue
        # 2) ATIVAR por atravessamento. Uma ativa por lado: a oposta pode ativar para lucrar na reversao.
        if not state["closing_only"]:
            for lado in ("LONG", "SHORT"):
                if any(x["side"] == lado and x["status"] == "ACTIVE" for x in state["orders"]):
                    continue
                pend = [x for x in state["orders"] if x["side"] == lado and x["status"] == "PENDING"]
                if not pend:
                    continue
                pend.sort(key=lambda x: x["price"], reverse=(lado == "SHORT"))
                perto = pend[0]
                atravessou = preco >= perto["price"] if lado == "LONG" else preco <= perto["price"]
                if not atravessou:
                    continue
                if effective_mode() == "REAL" and not abrir_posicao(lado, perto["qty"], round_price(perto["price"])):
                    continue
                perto["status"] = "ACTIVE"
                perto["entry"] = perto["price"]
                perto["best_price"] = perto["price"]
                maker, _t = current_fees()
                perto["taxa_abertura"] = abs(perto["entry"]) * perto["qty"] * maker
                perto["taxa_abertura_paga"] = True
                state["taxas_abertura_pagas"] = round(state["taxas_abertura_pagas"] + perto["taxa_abertura"], 6)
                mudou = True
                break
        if not mudou:
            return


# ---------------------------------------------------------------- motor

def teto():
    # Nunca mais que Qtd por lado, contando PENDING + ACTIVE.
    n = state["settings"]["orders_per_side"]
    for lado in ("LONG", "SHORT"):
        while len([x for x in state["orders"] if x["side"] == lado]) > n:
            pend = [x for x in state["orders"] if x["side"] == lado and x["status"] == "PENDING"]
            if not pend:
                break
            longe = max(pend, key=lambda x: x["price"]) if lado == "LONG" else min(pend, key=lambda x: x["price"])
            state["orders"] = [x for x in state["orders"] if x["id"] != longe["id"]]


def engine_tick(preco=None):
    # 1) Ler preco UMA vez (fora do lock, a rede nao bloqueia o dashboard). Mesmo parado. Nunca 0.
    if preco is None:
        preco = get_price()
    if preco is None:
        return
    with state_lock:
        state["price"] = preco
        state["last_price_at"] = time.strftime("%H:%M:%S", time.localtime())
        state["price_history"].append({"t": state["last_price_at"], "price": preco})
        state["price_history"] = state["price_history"][-240:]
        state["live_profit"] = calc_vivo(preco)
        if not state["running"]:
            return
        # 2) Fechar, 3) ativar, 4) nascer (dentro de fechar_ativa).
        ativar_fechar(preco)
        # 5) So depois mover. Se closing_only, nao move nem ativa: so fecha.
        if not state["closing_only"]:
            mover_pendentes(preco)
        teto()
        state["live_profit"] = calc_vivo(preco)
        meta = state["settings"]["target_profit"]
        if meta > 0 and lucro_total() >= meta and not state["closing_only"]:
            state["closing_only"] = True
            state["message"] = "Meta atingida. Modo FECHAR SO: nao abre mais, nao ativa mais."
        if state["closing_only"] and not any(o["status"] == "ACTIVE" for o in state["orders"]):
            state["running"] = False
            state["closing_only"] = False
            state["message"] = "Meta atingida. Ciclo parado sozinho."


def engine_loop():
    while True:
        try:
            engine_tick()
        except Exception:
            pass
        time.sleep(1.0)


# ---------------------------------------------------------------- iniciar / parar

def construir_grid(preco):
    # Grid a volta do preco. LONG e SHORT a 1 passo exato entre si, preco no meio.
    # Tudo derivado de 'topo' por multiplos exatos do passo: nunca 1.30, nunca 49.20.
    s = state["settings"]
    passo = s["step"]
    topo = round_price(preco + passo / 2)
    state["entry_price"] = preco
    state["price"] = preco
    state["orders"] = []
    for i in range(s["orders_per_side"]):
        nova_pendente("LONG", topo + passo * i)
        nova_pendente("SHORT", topo - passo * (i + 1))
    state["history"] = []
    state["realized_profit"] = 0.0
    state["live_profit"] = 0.0
    state["taxas_abertura_pagas"] = 0.0
    state["running"] = True
    state["closing_only"] = False
    state["message"] = "Grid construido a entrada = preco atual. A operar."
    aviso = mode_warning()
    if aviso:
        state["message"] += " " + aviso


def iniciar_robo():
    # Devolve (ok, mensagem, codigo http).
    with state_lock:
        if state["running"]:
            return True, "Ja esta a operar.", 200
    preco = None
    for _ in range(3):
        preco = get_price()
        if preco is not None and preco > 0:
            break
        time.sleep(1.0)
    if preco is None or preco <= 0:
        return False, "Sem preco da Bybit. Verifica a net / Render. Erro: " + (state["bybit_error"] or "sem resposta"), 503
    preparar_conta()
    with state_lock:
        if state["running"]:
            return True, "Ja esta a operar.", 200
        construir_grid(preco)
        return True, state["message"], 200


def parar_robo():
    with state_lock:
        state["running"] = False
        state["closing_only"] = False
        state["message"] = "Parado. Ativas na Bybit ficam como estao."


# ---------------------------------------------------------------- estado para o dashboard

def public_state():
    s = state["settings"]
    maker, taker = current_fees()
    total = lucro_total()
    saldo = saldo_papel()
    if effective_mode() == "REAL":
        real = get_balance()
        if real is not None:
            saldo = real
    return {
        "running": state["running"], "closing_only": state["closing_only"],
        "price": state["price"], "preco_atual": state["price"], "entry_price": state["entry_price"],
        "last_price_at": state["last_price_at"], "price_source": state["price_source"],
        "bybit_error": state["bybit_error"], "bybit_ok": state["price"] is not None,
        "message": state["message"], "settings": s, "saved_mode": s["mode"],
        "effective_mode": effective_mode(), "mode_warning": mode_warning(),
        "maker_fee": maker, "taker_fee": taker, "balance": saldo,
        "realized_profit": state["realized_profit"], "live_profit": state["live_profit"],
        "taxas_abertura_pagas": state["taxas_abertura_pagas"], "total_profit": total,
        "orders": state["orders"], "open": [o for o in state["orders"] if o["status"] == "ACTIVE"],
        "history": state["history"], "price_history": state["price_history"],
    }
