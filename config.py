# ND-SCALPING V6 - config.py
# Constantes e definicoes por defeito. Nenhum preco fixo aqui:
# a entrada e sempre o preco atual quando se carrega INICIAR.

import os

# Taxas da Bybit (fracao). Valores do escalao base (Non-VIP) de futuros USDT:
# maker 0.02%, taker 0.055%. Em REAL, ao INICIAR, o bot tenta ler as taxas
# reais da tua conta e usa essas. Podes forcar valores com variaveis de ambiente.
MAKER_FEE = float(os.environ.get("BYBIT_MAKER_FEE", "0.0002"))
TAKER_FEE = float(os.environ.get("BYBIT_TAKER_FEE", "0.00055"))

# 1 tick do BTCUSDT (futuros USDT) na Bybit = 0.1
TICK_SIZE = float(os.environ.get("BYBIT_TICK_SIZE", "0.1"))

PRICE_POLL_SECONDS = 1.0
TRAILING_ARM_FRACTION = 0.7
BALANCE_CACHE_SECONDS = 5.0

DEFAULT_SETTINGS = {
    "step": 40.0,
    "orders_per_side": 3,
    "qty": 0.001,
    "target_profit": 10.0,
    "leverage": 10,
    "mode": "PAPEL",
    # Futuros perpetuos USDT (LONG e SHORT). "BTC/USDT" sem ":USDT" e spot.
    "symbol": "BTC/USDT:USDT",
    "initial_paper_balance": 1000.0,
}
