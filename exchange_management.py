# ND-SCALPING V7 - exchange_management.py
# Tudo o que fala com a Bybit: preco, taxas, saldo, posicoes, abrir e fechar, diagnostico.
# Preco: API publica REST primeiro (sem chaves, sem ccxt), ccxt depois, ultimo valido se falharem.
# Conta (REAL): nada falha em silencio. Todos os erros vao para state e aparecem no dashboard.
# Hedge mode: LONG e SHORT em simultaneo, por isso toda a ordem leva positionIdx (1 = LONG, 2 = SHORT).
import json
import time
import urllib.request

from config import (BYBIT_REST_URL, FEE_MAKER, FEE_TAKER, chaves, clean_float, effective_mode,
                    round_price, state)

try:
    import ccxt
    _CCXT_ERRO = ""
except Exception as _e:
    ccxt = None
    _CCXT_ERRO = repr(_e)[:200]

_EXCHANGE = None
_FEES = {"maker": FEE_MAKER, "taker": FEE_TAKER}
_BALANCE = {"value": None}


def _erro(e):
    return (type(e).__name__ + ": " + str(e)).replace("\n", " ")[:300]


def dica(msg):
    # Traduz os erros mais comuns da Bybit para o que fazer.
    m = (msg or "").lower()
    if "10003" in m or "api key is invalid" in m or "invalid api" in m:
        return " -> Chave invalida: copia outra vez a API Key e o Secret da conta REAL (sem espacos) e confirma que nao sao de testnet/demo."
    if "10004" in m or "error sign" in m or "invalid signature" in m:
        return " -> Assinatura invalida: o API Secret esta errado."
    if "10005" in m or "permission denied" in m:
        return " -> Chave sem permissoes: na Bybit ativa Contratos USDT (Ordens + Posicoes) e Carteira (Leitura)."
    if "10010" in m or "unmatched ip" in m or "whitelist" in m:
        return " -> IP nao autorizado: a chave tem restricao de IP. Cria a chave sem restricao de IP (ou junta os IPs de saida do Render)."
    if "10002" in m or "timestamp" in m or "recv_window" in m:
        return " -> Relogio fora de sincronia com a Bybit."
    if "403" in m or "cloudfront" in m or "country" in m or "forbidden" in m:
        return " -> Bloqueio de regiao/IP: no Render usa a regiao Frankfurt (EU)."
    if "timed out" in m or "timeout" in m or "connection" in m:
        return " -> Sem resposta da Bybit (rede). Tenta outra vez."
    return ""


def _ja_estava(e):
    # Bybit devolve erro quando o modo/alavancagem ja tem o valor pedido. Nesse caso esta tudo bem.
    m = str(e).lower()
    return "110025" in m or "110043" in m or "not modified" in m


def get_exchange():
    global _EXCHANGE
    if _EXCHANGE is not None:
        return _EXCHANGE
    if ccxt is None:
        state["conta_error"] = "ccxt nao esta instalado (" + _CCXT_ERRO + "). Confirma o requirements.txt no Render."
        return None
    k, s = chaves()
    try:
        _EXCHANGE = ccxt.bybit({
            "apiKey": k, "secret": s, "enableRateLimit": True, "timeout": 15000,
            "options": {"defaultType": "swap", "adjustForTimeDifference": True, "recvWindow": 10000,
                        "fetchMarkets": ["linear"]},
        })
    except Exception as e:
        state["conta_error"] = "ccxt: " + _erro(e)
        return None
    return _EXCHANGE


# ---------------------------------------------------------------- preco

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


# ---------------------------------------------------------------- taxas e saldo (cache, sem rede)

def current_fees():
    # PAPEL/TESTE: taxas padrao da Bybit. REAL: taxas reais, lidas em segundo plano (refrescar_taxas).
    if effective_mode() != "REAL":
        return FEE_MAKER, FEE_TAKER
    return _FEES["maker"], _FEES["taker"]


def saldo_real():
    return _BALANCE["value"]


# ---------------------------------------------------------------- conta (REAL, com rede)

def refrescar_taxas():
    ex = get_exchange()
    if ex is None:
        return
    try:
        d = ex.fetch_trading_fee(state["settings"]["symbol"])
        if clean_float(d.get("maker"), 0) > 0:
            _FEES["maker"] = clean_float(d.get("maker"), _FEES["maker"])
        if clean_float(d.get("taker"), 0) > 0:
            _FEES["taker"] = clean_float(d.get("taker"), _FEES["taker"])
    except Exception:
        pass


def _extrair_usdt(b):
    # 1) ccxt ja parseado: {"USDT": {"total": x, "free": y}}
    u = b.get("USDT") or {}
    for k in ("total", "free"):
        if u.get(k) is not None:
            return float(u[k])
    t = (b.get("total") or {}).get("USDT")
    if t is not None:
        return float(t)
    # 2) resposta bruta v5 (UNIFIED/CONTRACT): info.list[].coin[] com walletBalance / equity / availableToWithdraw.
    #    E o que acontecia antes: em conta UNIFIED o ccxt nao preenchia "USDT" e devolvia None.
    try:
        for acc in (b.get("info") or {}).get("list") or []:
            for coin in acc.get("coin") or []:
                if str(coin.get("coin")) == "USDT":
                    for k in ("walletBalance", "equity", "availableToWithdraw"):
                        v = clean_float(coin.get(k), 0.0)
                        if v > 0:
                            return v
    except Exception:
        pass
    return None


def get_balance():
    # Saldo USDT da carteira (API privada). Conta unificada (UNIFIED) ou classica (CONTRACT).
    # Devolve None se falhar, e o motivo fica em state["conta_error"] (visivel no dashboard).
    ex = get_exchange()
    if ex is None:
        _BALANCE["value"] = None
        return None
    ultimo = ""
    for params in ({"accountType": "UNIFIED"}, {"accountType": "CONTRACT"}, {}):
        try:
            v = _extrair_usdt(ex.fetch_balance(params))
            if v is not None:
                _BALANCE["value"] = v
                state["conta_error"] = ""
                return v
            ultimo = "USDT nao encontrado na resposta"
        except Exception as e:
            ultimo = _erro(e)
    _BALANCE["value"] = None
    state["conta_error"] = "Saldo Bybit: " + ultimo + dica(ultimo)
    return None


def obter_posicoes():
    # {"LONG": x, "SHORT": y} em BTC, ou None se falhar.
    ex = get_exchange()
    if ex is None:
        return None
    try:
        rows = ex.fetch_positions([state["settings"]["symbol"]])
    except Exception as e:
        state["pos_aviso"] = "Posicoes Bybit: " + _erro(e)
        return None
    out = {"LONG": 0.0, "SHORT": 0.0}
    for r in rows:
        lado = str(r.get("side") or "").lower()
        q = clean_float(r.get("contracts") if r.get("contracts") is not None else (r.get("info") or {}).get("size"), 0.0)
        if lado == "long":
            out["LONG"] += q
        elif lado == "short":
            out["SHORT"] += q
    return out


def preparar_conta():
    # Antes de iniciar em REAL. Devolve (ok, erro). Se nao estiver tudo certo, o robo NAO inicia.
    s = state["settings"]
    ex = get_exchange()
    if ex is None:
        return False, state["conta_error"] or "Sem ligacao ccxt."
    if get_balance() is None:
        return False, state["conta_error"]
    try:
        ex.set_position_mode(True, s["symbol"])      # Hedge: LONG e SHORT em simultaneo
    except Exception as e:
        if not _ja_estava(e):
            msg = "Modo Hedge: " + _erro(e) + dica(str(e))
            state["conta_error"] = msg
            return False, msg
    try:
        ex.set_leverage(s["leverage"], s["symbol"])
    except Exception as e:
        if not _ja_estava(e):
            msg = "Alavancagem " + str(s["leverage"]) + "x: " + _erro(e) + dica(str(e))
            state["conta_error"] = msg
            return False, msg
    try:
        ex.cancel_all_orders(s["symbol"])
    except Exception:
        pass
    state["conta_error"] = ""
    return True, ""


def _idx(lado):
    return 1 if lado == "LONG" else 2


def abrir_posicao(lado, qty, preco):
    # So as ativas entram na Bybit. Entra a limite IOC, 0,1% a cruzar o preco (executa logo, com teto de
    # derrapagem). True so se a Bybit aceitou o pedido; senao o motivo fica em state["ordem_error"].
    ex = get_exchange()
    if ex is None:
        state["ordem_error"] = "Abrir " + lado + ": sem ligacao (" + (state["conta_error"] or "ccxt") + ")"
        return False
    limite = round_price(preco * (1.001 if lado == "LONG" else 0.999))
    try:
        ex.create_order(state["settings"]["symbol"], "limit", "buy" if lado == "LONG" else "sell", qty, limite,
                        {"timeInForce": "IOC", "positionIdx": _idx(lado)})
        state["ordem_error"] = ""
        return True
    except Exception as e:
        state["ordem_error"] = "Abrir " + lado + ": " + _erro(e) + dica(str(e))
        return False


def fechar_posicao(lado, qty):
    # Fecha a mercado, reduceOnly, na perna certa do hedge.
    ex = get_exchange()
    if ex is None:
        state["ordem_error"] = "Fechar " + lado + ": sem ligacao (" + (state["conta_error"] or "ccxt") + ")"
        return False
    try:
        ex.create_order(state["settings"]["symbol"], "market", "sell" if lado == "LONG" else "buy", qty, None,
                        {"reduceOnly": True, "positionIdx": _idx(lado)})
        state["ordem_error"] = ""
        return True
    except Exception as e:
        state["ordem_error"] = "Fechar " + lado + ": " + _erro(e) + dica(str(e))
        return False


# ---------------------------------------------------------------- diagnostico (so leitura, nao altera a conta)

def diagnostico():
    passos = []

    def add(nome, ok, detalhe):
        passos.append({"passo": nome, "ok": bool(ok), "detalhe": str(detalhe)})

    add("ccxt instalado", ccxt is not None, getattr(ccxt, "__version__", "") if ccxt is not None else _CCXT_ERRO)
    k, s = chaves()
    add("Chaves no Render", k and s,
        "BYBIT_API_KEY: %d caracteres | BYBIT_API_SECRET: %d caracteres%s" % (
            len(k), len(s), "" if (k and s) else " -> define as duas variaveis no Render (Environment)"))
    p = fetch_bybit_rest()
    add("Preco publico (REST)", p, p if p else (state["bybit_error"] or "sem resposta"))
    if ccxt is None or not (k and s):
        return passos
    ex = get_exchange()
    v = get_balance()
    add("Saldo (API privada)", v is not None, ("%.2f USDT" % v) if v is not None else state["conta_error"])
    if v is None:
        return passos
    try:
        ex.fetch_positions([state["settings"]["symbol"]])
        add("Posicoes (permissao Contratos)", True, "ok")
    except Exception as e:
        add("Posicoes (permissao Contratos)", False, _erro(e) + dica(str(e)))
    return passos
