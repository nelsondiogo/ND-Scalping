# ND-SCALPING V8.1 - trading.py
# Regra Geral. So 3 coisas mexem nas ordens: ativar_fechar, flutuar_grid, construir_grid.
# Ordem de cada volta: 1) ler preco, 2) fechar (alvo/trava/stop), 3) ativar atravessadas,
# 4) flutuar a grid, 5) teto e metas.
#
# GRID DE ROMPIMENTO (LONG so acima do preco, SHORT so abaixo):
#   - LONG pendente ativa quando o preco SOBE ate ao nivel (preco >= nivel).
#   - SHORT pendente ativa quando o preco DESCE ate ao nivel (preco <= nivel).
#   - Quem ativa primeiro e SEMPRE a pendente MAIS PROXIMA do preco:
#       LONG  -> a de menor preco   |   SHORT -> a de maior preco.
#     (V8 testava a mais distante: o preco nunca a alcancava, a grid recentrava-se antes
#      e nenhuma ordem ativava. Corrigido na V8.1.)
#
# COMO GANHA EM ALTA, BAIXA E NEUTRO (grid hedge simetrico):
#   - LATERAL/NEUTRO: o preco oscila e fecha LONGs e SHORTs em cadeia; a trava sai no lucro
#     antes do alvo quando o preco recua 1 tick depois de estar positivo.
#   - TENDENCIA (alta ou baixa): o lado da tendencia fecha uma volta apos outra; o lado
#     contrario ativa 1 posicao e e cortado pelo STOP DE SANGRAMENTO (perda limitada a
#     stop_steps x passo x qty). O lucro das voltas ganhas supera sempre a perda do stop:
#     em N passos de tendencia o lado vencedor lucra ~N voltas e o perdedor perde 1 stop.
#   - A grid FLUTUA: se o preco escapa da grelha (mais de 1 passo sem nenhuma pendente
#     colada), as pendentes recentralizam-se ao redor do preco. Ativas nunca sao arrastadas.
#     A ativacao corre ANTES de a grid flutuar, por isso o nivel mais proximo e ativado
#     no instante em que o preco o toca.
#
# TRAVAS RIGIDAS:
#   - Stop de sangramento: nenhuma ativa fica pendurada mais de stop_steps passos no negativo.
#   - Anti-rajada: entre duas entradas do mesmo lado ha minimo "gap" (50% do passo) OU 90 s
#     de espera. Timeout garante que um lado nunca fica congelado.
#   - So fecha no lucro (alvo/trava). O stop e a unica saida no negativo e tem teto fixo.
import time

from config import (MIN_NOTIONAL, TICK, effective_mode, gap_atual, mode_warning, round_price,
                    state, state_lock, stop_distancia)
from exchange_management import (abrir_posicao, current_fees, fechar_posicao, get_balance, get_price,
                                 obter_posicoes, preparar_conta, refrescar_taxas, saldo_real)

REENTRADA_TIMEOUT_S = 90   # um lado nunca fica bloqueado mais de 90 s pela anti-rajada


# ---------------------------------------------------------------- calculos

def lucro_passos(entry, preco, lado, qty):
    return (preco - entry) * qty if lado == "LONG" else (entry - preco) * qty


def taxa_fechamento(preco, qty):
    _m, taker = current_fees()
    return abs(preco) * qty * taker


def net_profit(entry, preco, lado, qty):
    # Lucro vivo / trava = lucro_passos - taxa_fechamento. Abertura ja foi paga no saldo.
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
    for _ in range(40):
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
    # Uma ativa fechou: nasce 1 nova pendente no FIM da fila do mesmo lado, a passo exato.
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
    nova_pendente(lado, afasta(lado, novo))


def mover_oposta(lado_fechado, slot):
    # O lugar onde a ativa fechou ficou livre: a pendente MAIS DISTANTE do lado oposto
    # troca-se para la, mantendo a grelha compacta a volta do preco.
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
    # Anti-rajada: a ultima ativacao deste lado tem de estar a >= gap de distancia
    # OU 90 s ter passado. O timeout e a trava rigida: nenhum lado fica morto.
    # round(..., 1): evita que 24.999999 (ruido de decimais) bloqueie uma distancia de 25.
    rec = state["last_open"].get(lado)
    if rec is None:
        return True
    ultimo_preco, ts = rec
    if round(abs(preco - ultimo_preco), 1) >= gap_atual():
        return True
    return (time.time() - ts) > REENTRADA_TIMEOUT_S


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
    state["realized_all"] = round(state["realized_all"] + lucro, 6)
    state["last_close"][lado] = round_price(preco)
    state["history"].insert(0, {
        "id": o["id"], "side": lado, "entry": slot, "exit": round_price(preco),
        "qty": o["qty"], "profit": round(lucro, 6), "taxa_abertura": round(o.get("taxa_abertura", 0.0), 6),
        "taxa_fechamento": round(taxa_fecho, 6), "target": alvo, "trailing": trava, "reason": motivo,
        "closed_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
    })
    state["history"] = state["history"][:500]
    state["history_all"] += 1
    state["message"] = lado + " fechada (" + motivo + "): " + ("%.4f" % lucro) + " USDT"
    nascer_atras(lado, slot)
    mover_oposta(lado, slot)


def _fechar_alguma(preco, passo, stop_dano):
    # Devolve True se fechou alguma ativa (alvo, trava ou stop).
    for o in list(state["orders"]):
        if o["status"] != "ACTIVE" or o.get("entry") is None:
            continue
        lado = o["side"]
        gross = lucro_passos(o["entry"], preco, lado, o["qty"])
        lucro = gross - taxa_fechamento(preco, o["qty"])
        alvo = round_price(o["entry"] + passo) if lado == "LONG" else round_price(o["entry"] - passo)
        o["target_price"] = alvo
        passou_alvo = preco >= alvo if lado == "LONG" else preco <= alvo
        if lucro >= 0:
            o["trailing_armed"] = True
            if o.get("best_price") is None:
                o["best_price"] = preco
            elif lado == "LONG":
                o["best_price"] = max(o["best_price"], preco)
            else:
                o["best_price"] = min(o["best_price"], preco)
        trava = None
        if o["trailing_armed"] and o.get("best_price") is not None:
            trava = round_price(o["best_price"] - TICK) if lado == "LONG" else round_price(o["best_price"] + TICK)
            o["trailing_price"] = trava
        bateu_trava = trava is not None and lucro > 0 and (preco <= trava if lado == "LONG" else preco >= trava)
        bateu_stop = gross <= -(stop_dano * o["qty"])   # stop_dano esta em USDT de preco; gross em USDT de lucro
        if not passou_alvo and not bateu_trava and not bateu_stop:
            continue
        motivo = "Alvo" if passou_alvo else ("Trava" if bateu_trava else "Stop")
        if effective_mode() == "REAL" and not fechar_posicao(lado, o["qty"]):
            continue
        fechar_ativa(o, preco, motivo)
        return True
    return False


def proxima_a_ativar(lado, preco):
    # A pendente atravessada pelo preco que ativa PRIMEIRO = a mais PROXIMA do preco.
    #   LONG  (acima do preco): ativa com preco >= nivel -> a de MENOR nivel.
    #   SHORT (abaixo do preco): ativa com preco <= nivel -> a de MAIOR nivel.
    if lado == "LONG":
        cruzadas = [x for x in state["orders"]
                    if x["side"] == "LONG" and x["status"] == "PENDING" and preco >= x["price"]]
        return min(cruzadas, key=lambda x: x["price"]) if cruzadas else None
    cruzadas = [x for x in state["orders"]
                if x["side"] == "SHORT" and x["status"] == "PENDING" and preco <= x["price"]]
    return max(cruzadas, key=lambda x: x["price"]) if cruzadas else None


def _ativar_alguma(preco):
    # Devolve True se ativou alguma pendente atravessada pelo preco.
    for lado in ("LONG", "SHORT"):
        cand = proxima_a_ativar(lado, preco)
        if cand is None:
            continue
        if not reentrada_liberada(lado, cand["price"]):
            continue
        if effective_mode() == "REAL" and not abrir_posicao(lado, cand["qty"], preco):
            continue
        cand["status"] = "ACTIVE"
        cand["entry"] = cand["price"]
        cand["best_price"] = cand["price"]
        maker, taker = current_fees()
        taxa = taker if effective_mode() == "REAL" else maker
        cand["taxa_abertura"] = abs(cand["entry"]) * cand["qty"] * taxa
        cand["taxa_abertura_paga"] = True
        state["taxas_abertura_pagas"] = round(state["taxas_abertura_pagas"] + cand["taxa_abertura"], 6)
        state["last_open"][lado] = (cand["price"], time.time())
        return True
    return False


def ativar_fechar(preco):
    # Primeiro fecha (alvo/trava/stop), depois ativa as atravessadas, na mesma volta.
    # Repete ate estabilizar: uma fechada liberta slot, uma ativada pode fechar logo a seguir.
    s = state["settings"]
    passo = s["step"]
    stop_dano = stop_distancia()          # distancia maxima (USDT de preco) por ativa: passos x passo
    for _ in range(300):
        if _fechar_alguma(preco, passo, stop_dano):
            continue
        if state["closing_only"]:
            return
        if not _ativar_alguma(preco):
            return


def flutuar_grid(preco):
    # A grid acompanha o preco: se de algum lado nao houver pendente colada ao preco
    # (dentro de 1 passo), as pendentes desse lado recentralizam-se ao redor dele.
    # Ativas nunca sao movidas. So corre com o robo ligado e fora do modo fechar-so.
    if state["closing_only"]:
        return
    s = state["settings"]
    passo = s["step"]
    n = s["orders_per_side"]

    def colada(lado):
        for o in state["orders"]:
            if o["side"] != lado or o["status"] != "PENDING":
                continue
            if abs(o["price"] - preco) < passo:
                return True
        return False

    for lado in ("LONG", "SHORT"):
        if colada(lado):
            continue
        # Preço escapou deste lado: reconstruir as PENDENTES centradas no preco.
        topo = round_price(preco + passo / 2)
        ativas = [o for o in state["orders"] if o["status"] == "ACTIVE"]
        state["orders"] = list(ativas)   # apaga as pendentes deste lado (e do outro, repostas ja a seguir)
        slots = [round_price(topo + passo * i) for i in range(n)] if lado == "LONG" \
            else [round_price(topo - passo * (i + 1)) for i in range(n)]
        for slot in slots:
            nova_pendente(lado, afasta(lado, slot))
        # repor tambem as pendentes do lado oposto, se este era o unico colado
        if not colada("SHORT" if lado == "LONG" else "LONG"):
            outro = "SHORT" if lado == "LONG" else "LONG"
            otopo = round_price(preco + passo / 2)
            oslots = [round_price(otopo + passo * i) for i in range(n)] if outro == "LONG" \
                else [round_price(otopo - passo * (i + 1)) for i in range(n)]
            for slot in oslots:
                nova_pendente(outro, afasta(outro, slot))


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
        flutuar_grid(preco)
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
    state["last_close"] = {"LONG": None, "SHORT": None}
    state["last_open"] = {"LONG": None, "SHORT": None}
    for i in range(s["orders_per_side"]):
        nova_pendente("LONG", topo + passo * i)
        nova_pendente("SHORT", topo - passo * (i + 1))
    state["history"] = []            # historico do ciclo (bate com "Lucro obtido")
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
    s = state["settings"]
    if effective_mode() == "REAL":
        # Minimo da Bybit BTCUSDT: qty >= max(0.001, 100/preco). Falhar aqui evita o
        # erro "min notional" a cada ordem em REAL.
        if s["qty"] * preco < MIN_NOTIONAL:
            return False, ("REAL nao iniciado: Qty %.4f BTC = %.1f USDT, abaixo do minimo da Bybit (100 USDT). "
                           "Sobe o Qty para pelo menos %.4f BTC nos Ajustes." % (s["qty"], s["qty"] * preco, MIN_NOTIONAL / preco + 0.0005)), 503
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
    # taxas incidem sobre o valor da ordem (preco x qty), nao sobre o lucro da volta
    ref = state["price"] or state["entry_price"] or 0.0
    volta_liq = s["step"] * s["qty"] - ref * s["qty"] * (maker + taker)
    return {
        "running": state["running"], "closing_only": state["closing_only"],
        "price": state["price"], "preco_atual": state["price"], "entry_price": state["entry_price"],
        "last_price_at": state["last_price_at"], "price_source": state["price_source"],
        "bybit_error": state["bybit_error"], "conta_error": erros, "bybit_ok": state["price"] is not None,
        "message": state["message"], "settings": s, "saved_mode": s["mode"],
        "effective_mode": effective_mode(), "mode_warning": mode_warning(),
        "maker_fee": maker, "taker_fee": taker, "balance": saldo,
        "realized_profit": state["realized_profit"], "live_profit": state["live_profit"],
        "realized_all": state["realized_all"], "fechos_total": state["history_all"],
        "taxas_abertura_pagas": state["taxas_abertura_pagas"], "total_profit": total,
        "gap": gap_atual(), "stop_steps": s["stop_steps"], "stop_usdt": stop_distancia() * s["qty"],
        "risco_por_ativa": round(stop_distancia() * s["qty"], 4),
        "lucro_por_volta": round(volta_liq, 4),
        "last_close": state["last_close"],
        "orders": state["orders"], "open": [o for o in state["orders"] if o["status"] == "ACTIVE"],
        "history": state["history"], "price_history": state["price_history"],
    }
