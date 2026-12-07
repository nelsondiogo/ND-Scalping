# ND-SCALPING V7 - trading.py
# Regra Geral. So 3 coisas mexem nas ordens: nascer_atras, mover_oposta, ativar_fechar.
# Ordem de cada volta: 1) ler preco, 2) fechar, 3) ativar, 4) nascer, 5) mover.
# GRID FLUTUANTE POR TROCA DE LUGAR (nao ha mais "seguir o preco"):
#   - Quando uma ativa fecha (alvo ou trava), nasce 1 nova no FIM DA FILA do mesmo lado,
#     a passo exato atras da ultima.
#   - O lugar onde ela ativou ficou livre: a pendente MAIS DISTANTE do lado oposto passa a ocupa-lo.
#   - Ativa que nao fecha fica parada a sangrar, sozinha: nao move, nao fecha no negativo,
#     nao arrasta a grid.
# INTERVALO DE REENTRADA (gap): depois de fechar, o lado so volta a ativar quando o preco se
#   afasta mais "gap" do preco de fecho. Evita ativar 2 ou 3 em simultaneo na mesma direcao
#   e protege de um recuo imediato deixar outra ativa pendurada.
# PASSO: todas as ordens ficam numa grelha exata (multiplos do passo a partir da primeira).
# ATIVAR: LONG ativa com preco >= inicio. SHORT ativa com preco <= inicio.
# FECHAR: ao passar o alvo (entrada +/- passo) fecha com lucro; antes do alvo fecha pela trava
#   (arma com lucro >= 0, guarda o melhor preco, recuou 1 tick fecha a mercado). So fecha com lucro.
# LUCRO: vivo = passos a favor - taxa de fecho. Abertura ja foi paga: sai do saldo, nao do lucro.
import time

from config import (TICK, effective_mode, gap_atual, mode_warning, round_price, state, state_lock)
from exchange_management import (abrir_posicao, current_fees, fechar_posicao, get_balance, get_price,
                                 obter_posicoes, preparar_conta, refrescar_taxas, saldo_real)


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
    return round(state["realized_profit"] + state["live_profit"], 6)


def saldo_papel():
    # A taxa de abertura e paga no inicio, como a Bybit: sai do saldo, nao do lucro.
    return round(state["settings"]["initial_paper_balance"] + lucro_total() - state["taxas_abertura_pagas"], 6)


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


def afasta(lado, preco):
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


def nascer_atras(lado, ref=None):
    s = state["settings"]
    passo = s["step"]
    rows = [o for o in state["orders"] if o["side"] == lado]
    if len(rows) >= s["orders_per_side"]:
        return
    if rows:
        ultimo = max(preco_da(o) for o in rows) if lado == "LONG" else min(preco_da(o) for o in rows)
    elif ref is not None:
        ultimo = ref
    else:
        preco = state["price"]
        if preco is None:
            return
        ultimo = preco - passo / 2 if lado == "LONG" else preco + passo / 2
    novo = ultimo + passo if lado == "LONG" else ultimo - passo
    preco = state["price"]
    if preco is not None:
        for _ in range(1000):
            if (lado == "LONG" and novo > preco) or (lado == "SHORT" and novo < preco):
                break
            novo = novo + passo if lado == "LONG" else novo - passo
    nova_pendente(lado, afasta(lado, novo))


def mover_oposta(lado_fechado, slot):
    oposto = "SHORT" if lado_fechado == "LONG" else "LONG"
    preco = state["price"]
    pend = [o for o in state["orders"] if o["side"] == oposto and o["status"] == "PENDING"]
    if not pend:
        return
    if oposto == "SHORT":
        longe = min(pend, key=lambda o: o["price"])
        pode = longe["price"] < slot and (preco is None or slot < preco)
    else:
        longe = max(pend, key=lambda o: o["price"])
        pode = longe["price"] > slot and (preco is None or slot > preco)
    if pode and not existe(oposto, slot) and not existe_oposto(oposto, slot):
        longe["price"] = round_price(slot)


# ---------------------------------------------------------------- fechar e ativar

def reentrada_liberada(lado, preco):
    # Intervalo de reentrada: so ativa se o preco ja se afastou >= gap do ultimo fecho do lado.
    # Se nunca fechou (inicio do ciclo), liberta.
    lc = state["last_close"][lado]
    if lc is None:
        return True
    gap = gap_atual()
    if lado == "LONG":
        return preco >= lc + gap
    return preco <= lc - gap


def fechar_ativa(o, preco, motivo):
    lucro = net_profit(o["entry"], preco, o["side"], o["qty"])
    taxa_fecho = taxa_fechamento(preco, o["qty"])
    passo = state["settings"]["step"]
    lado = o["side"]
    slot = o["entry"]
    alvo = round_price(slot + passo) if lado == "LONG" else round_price(slot - passo)
    trava = o.get("trailing_price")
    state["orders"] = [x for x in state["orders"] if x["id"] != o["id"]]
    state["realized_profit"] = round(state["realized_profit"] + lucro, 6)
    state["last_close"][lado] = round_price(preco)     # marca o fecho para o intervalo de reentrada
    state["history"].insert(0, {
        "id": o["id"], "side": lado, "entry": slot, "exit": round_price(preco),
        "qty": o["qty"], "profit": round(lucro, 6), "taxa_abertura": round(o.get("taxa_abertura", 0.0), 6),
        "taxa_fechamento": round(taxa_fecho, 6), "target": alvo, "trailing": trava, "reason": motivo,
        "closed_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
    })
    state["message"] = lado + " fechada a mercado: " + motivo
    nascer_atras(lado, slot)
    mover_oposta(lado, slot)


def ativar_fechar(preco):
    # Primeiro fecha, depois ativa, na mesma volta, com o mesmo preco. Repete ate estabilizar.
    s = state["settings"]
    for _ in range(100):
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
            if not passou_alvo and not (bateu_trava and lucro > 0):
                continue
            if effective_mode() == "REAL" and not fechar_posicao(lado, o["qty"]):
                continue
            fechar_ativa(o, preco, "Alvo" if passou_alvo else "Trava")
            mudou = True
            break
        if mudou:
            continue
        # 2) ATIVAR por atravessamento, com intervalo de reentrada (gap).
        if not state["closing_only"]:
            for lado in ("LONG", "SHORT"):
                pend = [x for x in state["orders"] if x["side"] == lado and x["status"] == "PENDING"]
                if not pend:
                    continue
                pend.sort(key=lambda x: x["price"], reverse=(lado == "SHORT"))
                perto = pend[0]
                atravessou = preco >= perto["price"] if lado == "LONG" else preco <= perto["price"]
                if not atravessou:
                    continue
                if not reentrada_liberada(lado, preco):
                    # Fechou ha pouco: o preco ainda nao se afastou o suficiente.
                    # A pendente fica a espera; se o preco recuar, nao fica ativa pendurada.
                    continue
                if effective_mode() == "REAL" and not abrir_posicao(lado, perto["qty"], preco):
                    continue
                perto["status"] = "ACTIVE"
                perto["entry"] = perto["price"]
                perto["best_price"] = perto["price"]
                maker, taker = current_fees()
                taxa = taker if effective_mode() == "REAL" else maker
                perto["taxa_abertura"] = abs(perto["entry"]) * perto["qty"] * taxa
                perto["taxa_abertura_paga"] = True
                state["taxas_abertura_pagas"] = round(state["taxas_abertura_pagas"] + perto["taxa_abertura"], 6)
                mudou = True
                break
        if not mudou:
            return


# ---------------------------------------------------------------- motor

def teto():
    n = state["settings"]["orders_per_side"]
    for lado in ("LONG", "SHORT"):
        while len([x for x in state["orders"] if x["side"] == lado]) > n:
            pend = [x for x in state["orders"] if x["side"] == lado and x["status"] == "PENDING"]
            if not pend:
                break
            longe = max(pend, key=lambda x: x["price"]) if lado == "LONG" else min(pend, key=lambda x: x["price"])
            state["orders"] = [x for x in state["orders"] if x["id"] != longe["id"]]


def engine_tick(preco=None):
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
        ativar_fechar(preco)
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


def conferir_posicoes():
    pos = obter_posicoes()
    if pos is None:
        return
    esp = {"LONG": 0.0, "SHORT": 0.0}
    for o in list(state["orders"]):
        if o["status"] == "ACTIVE":
            esp[o["side"]] += o["qty"]
    q = state["settings"]["qty"]
    if any(abs(pos[l] - esp[l]) > q / 2 for l in ("LONG", "SHORT")):
        state["pos_aviso"] = "Posicao na Bybit diferente do robo: Bybit LONG %.4f / SHORT %.4f, robo LONG %.4f / SHORT %.4f" % (
            pos["LONG"], pos["SHORT"], esp["LONG"], esp["SHORT"])
    else:
        state["pos_aviso"] = ""


def conta_loop():
    n = 0
    while True:
        try:
            if effective_mode() == "REAL":
                get_balance()
                if n % 12 == 0:
                    refrescar_taxas()
                if state["running"]:
                    conferir_posicoes()
            n += 1
        except Exception:
            pass
        time.sleep(5.0)


# ---------------------------------------------------------------- iniciar / parar

def construir_grid(preco):
    s = state["settings"]
    passo = s["step"]
    topo = round_price(preco + passo / 2)
    state["entry_price"] = preco
    state["price"] = preco
    state["orders"] = []
    state["last_close"] = {"LONG": None, "SHORT": None}   # ciclo novo: sem intervalo de reentrada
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
    if effective_mode() == "REAL":
        ok, erro = preparar_conta()
        if not ok:
            with state_lock:
                state["message"] = "REAL nao iniciado. " + erro
            return False, state["message"], 503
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
    real_mode = effective_mode() == "REAL"
    saldo = saldo_real() if real_mode else saldo_papel()
    erros = " | ".join(x for x in (state["conta_error"], state["ordem_error"], state["pos_aviso"]) if x) if real_mode else ""
    return {
        "running": state["running"], "closing_only": state["closing_only"],
        "price": state["price"], "preco_atual": state["price"], "entry_price": state["entry_price"],
        "last_price_at": state["last_price_at"], "price_source": state["price_source"],
        "bybit_error": state["bybit_error"], "conta_error": erros, "bybit_ok": state["price"] is not None,
        "message": state["message"], "settings": s, "saved_mode": s["mode"],
        "effective_mode": effective_mode(), "mode_warning": mode_warning(),
        "maker_fee": maker, "taker_fee": taker, "balance": saldo,
        "realized_profit": state["realized_profit"], "live_profit": state["live_profit"],
        "taxas_abertura_pagas": state["taxas_abertura_pagas"], "total_profit": total,
        "gap": gap_atual(), "last_close": state["last_close"],
        "orders": state["orders"], "open": [o for o in state["orders"] if o["status"] == "ACTIVE"],
        "history": state["history"], "price_history": state["price_history"],
    }
