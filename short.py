"""
short.py — Stratégie short selling
Bob peut profiter des baisses via les marchés futures Binance.
Uniquement activé en régime TRENDING_DOWN ou VOLATILE confirmé.
Capital maximum short : 30% du portefeuille (plus risqué que le long).
"""

import logging
from binance.exceptions import BinanceAPIException
from regime import Regime

log = logging.getLogger("BOB")

MAX_SHORT_RISK   = 0.30   # Max 30% du capital sur positions short
LEVERAGE_DEFAULT = 2      # Levier x2 par défaut (conservateur)
LEVERAGE_MAX     = 3      # Jamais au-delà de x3


def is_short_enabled(regime: Regime, macro_trend: str) -> bool:
    """
    Bob ne shorte que dans des conditions claires :
    - Régime baissier confirmé
    - Macro BTC bearish
    """
    return (
        regime == Regime.TRENDING_DOWN and
        macro_trend == "bearish"
    )


def get_short_signal(signal: dict, regime: Regime) -> bool:
    """
    Signal d'entrée short :
    - RSI suracheté sur les 3 timeframes
    - EMA croisement baissier
    - Macro baissière
    """
    if regime not in (Regime.TRENDING_DOWN, Regime.VOLATILE):
        return False

    tf_1h  = signal.get("tf_1h",  {})
    tf_15m = signal.get("tf_15m", {})
    tf_5m  = signal.get("tf_5m",  {})

    return (
        tf_1h.get("rsi",  50) > 65 and
        tf_15m.get("rsi", 50) > 62 and
        tf_5m.get("rsi",  50) > 60 and
        tf_15m.get("ema_cross_down", False)
    )


def open_short(client, symbol: str, usdt_amount: float, price: float,
               leverage: int = LEVERAGE_DEFAULT) -> dict | None:
    """
    Ouvre une position short sur Binance Futures.
    Retourne les infos de la position ou None si échec.
    """
    futures_symbol = symbol  # même format sur Binance Futures

    try:
        # Configuration du levier
        lev = min(leverage, LEVERAGE_MAX)
        client.futures_change_leverage(symbol=futures_symbol, leverage=lev)

        # Calcul de la quantité
        notional = usdt_amount * lev
        qty      = round(notional / price, 3)

        order = client.futures_create_order(
            symbol=futures_symbol,
            side="SELL",
            type="MARKET",
            quantity=qty,
        )

        log.info(f"  SHORT OUVERT {symbol} | qty={qty} | levier x{lev} | ~{usdt_amount:.2f} USDT")

        return {
            "symbol":   symbol,
            "qty":      qty,
            "entry":    price,
            "leverage": lev,
            "usdt":     usdt_amount,
            "type":     "short",
            "order_id": order.get("orderId"),
        }

    except BinanceAPIException as e:
        log.error(f"  Erreur short {symbol}: {e}")
        return None


def close_short(client, symbol: str, qty: float) -> bool:
    """Ferme une position short (rachat)."""
    try:
        client.futures_create_order(
            symbol=symbol,
            side="BUY",
            type="MARKET",
            quantity=qty,
        )
        log.info(f"  SHORT FERMÉ {symbol} | qty={qty}")
        return True
    except BinanceAPIException as e:
        log.error(f"  Erreur fermeture short {symbol}: {e}")
        return False


def get_short_pnl(entry_price: float, current_price: float, leverage: int) -> float:
    """
    Calcule le PnL d'une position short.
    PnL positif = le prix a baissé (Bob a raison).
    """
    return ((entry_price - current_price) / entry_price) * leverage


def should_close_short(entry: float, current: float, leverage: int,
                        stop_loss=0.03, take_profit=0.06) -> tuple:
    """
    Vérifie si une position short doit être fermée.
    Stop-loss et take-profit exprimés en % sans levier.
    """
    pnl = get_short_pnl(entry, current, leverage)
    raw_move = (current - entry) / entry

    if raw_move >= stop_loss:
        return True, f"STOP-LOSS SHORT +{raw_move*100:.1f}% contre Bob"
    if pnl >= take_profit * leverage:
        return True, f"TAKE-PROFIT SHORT PnL={pnl*100:.1f}%"
    return False, ""
