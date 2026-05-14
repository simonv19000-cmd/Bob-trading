"""
strategy.py — Stratégie multi-timeframe + signaux
Analyse sur 3 niveaux :
  1h  → contexte de tendance
  15m → confirmation de direction
  5m  → timing d'entrée précis

Adapte la stratégie au régime de marché détecté.
"""

import pandas as pd
import ta
from regime import Regime


def get_klines(client, symbol: str, interval: str, limit: int = 100) -> pd.DataFrame:
    raw = client.get_klines(symbol=symbol, interval=interval, limit=limit)
    df  = pd.DataFrame(raw, columns=[
        "time","open","high","low","close","volume",
        "close_time","quote_vol","trades","tbb","tbq","ignore"
    ])
    for col in ["open","high","low","close","volume"]:
        df[col] = df[col].astype(float)
    return df


def analyze_timeframe(df: pd.DataFrame, rsi_buy=35, rsi_sell=68) -> dict:
    """Analyse complète sur un seul timeframe."""
    close = df["close"]
    high  = df["high"]
    low   = df["low"]
    vol   = df["volume"]

    rsi   = ta.momentum.RSIIndicator(close, window=14).rsi()
    ema9  = ta.trend.EMAIndicator(close, window=9).ema_indicator()
    ema21 = ta.trend.EMAIndicator(close, window=21).ema_indicator()
    ema50 = ta.trend.EMAIndicator(close, window=50).ema_indicator()
    macd  = ta.trend.MACD(close)

    vol_mean = vol.rolling(20).mean().iloc[-1]
    vol_ok   = vol.iloc[-1] > vol_mean * 0.8
    vol_spike= vol.iloc[-1] > vol_mean * 2.0

    last_rsi  = rsi.iloc[-1]
    last_ema9 = ema9.iloc[-1]
    last_ema21= ema21.iloc[-1]
    last_ema50= ema50.iloc[-1]
    last_close= close.iloc[-1]
    macd_hist = macd.macd_diff().iloc[-1]

    # Croisement EMA récent (3 dernières bougies)
    ema_cross_up = any(
        ema9.iloc[i-1] < ema21.iloc[i-1] and ema9.iloc[i] >= ema21.iloc[i]
        for i in range(-3, 0)
    )
    ema_cross_down = any(
        ema9.iloc[i-1] > ema21.iloc[i-1] and ema9.iloc[i] <= ema21.iloc[i]
        for i in range(-3, 0)
    )

    return {
        "rsi":           round(last_rsi, 2),
        "close":         last_close,
        "ema9":          last_ema9,
        "ema21":         last_ema21,
        "ema50":         last_ema50,
        "macd_hist":     macd_hist,
        "vol_ok":        vol_ok,
        "vol_spike":     vol_spike,
        "ema_cross_up":  ema_cross_up,
        "ema_cross_down":ema_cross_down,
        "bullish":       last_rsi < rsi_buy and last_ema9 > last_ema21 and vol_ok,
        "bearish":       last_rsi > rsi_sell and last_ema9 < last_ema21,
    }


def get_signal(client, symbol: str, regime: Regime, rsi_buy=35, rsi_sell=68) -> dict:
    """
    Signal multi-timeframe complet.
    Les trois timeframes doivent être alignés pour valider un signal fort.
    """
    try:
        df_1h  = get_klines(client, symbol, "1h",  limit=100)
        df_15m = get_klines(client, symbol, "15m", limit=100)
        df_5m  = get_klines(client, symbol, "5m",  limit=100)

        tf_1h  = analyze_timeframe(df_1h,  rsi_buy, rsi_sell)
        tf_15m = analyze_timeframe(df_15m, rsi_buy, rsi_sell)
        tf_5m  = analyze_timeframe(df_5m,  rsi_buy, rsi_sell)

        price = tf_5m["close"]

        # ── Stratégie selon le régime ──────────────────────────────────────
        if regime in (Regime.TRENDING_UP, Regime.TRENDING_DOWN):
            # Stratégie momentum : alignement des 3 TF requis
            buy_signal = (
                tf_1h["bullish"] and
                tf_15m["bullish"] and
                tf_5m["bullish"] and
                tf_5m["vol_ok"]
            )
            sell_signal = (
                tf_1h["bearish"] or
                (tf_15m["bearish"] and tf_5m["bearish"])
            )
            strategy = "momentum"

        elif regime == Regime.RANGE:
            # Stratégie mean reversion : RSI extrême + confirmation 15m
            buy_signal = (
                tf_5m["rsi"] < 30 and
                tf_15m["rsi"] < 38 and
                tf_5m["vol_ok"]
            )
            sell_signal = (
                tf_5m["rsi"] > 70 or
                tf_15m["rsi"] > 65
            )
            strategy = "mean_reversion"

        else:  # VOLATILE
            # Pas de trading en volatilité extrême — trop risqué
            buy_signal  = False
            sell_signal = False
            strategy    = "suspended"

        # Signal fort = croisement EMA + alignement 3 TF
        strong_buy = buy_signal and tf_15m["ema_cross_up"] and tf_5m["ema_cross_up"]

        return {
            "symbol":      symbol,
            "price":       price,
            "buy":         buy_signal,
            "sell":        sell_signal,
            "strong_buy":  strong_buy,
            "strategy":    strategy,
            "rsi_5m":      tf_5m["rsi"],
            "rsi_15m":     tf_15m["rsi"],
            "rsi_1h":      tf_1h["rsi"],
            "vol_spike":   tf_5m["vol_spike"],
            "regime":      regime,
            "tf_1h":       tf_1h,
            "tf_15m":      tf_15m,
            "tf_5m":       tf_5m,
        }

    except Exception as e:
        return {
            "symbol": symbol, "price": 0, "buy": False, "sell": False,
            "strong_buy": False, "strategy": "error", "error": str(e),
            "rsi_5m": 50, "rsi_15m": 50, "rsi_1h": 50,
            "vol_spike": False, "regime": regime,
        }
