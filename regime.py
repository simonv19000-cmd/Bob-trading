"""
regime.py — Détecteur de régime de marché
Classifie le marché en : TRENDING_UP / TRENDING_DOWN / RANGE / VOLATILE
Utilisé par Bob pour adapter sa stratégie au contexte réel.
"""

import pandas as pd
import ta
from enum import Enum


class Regime(str, Enum):
    TRENDING_UP   = "trending_up"
    TRENDING_DOWN = "trending_down"
    RANGE         = "range"
    VOLATILE      = "volatile"


def detect_regime(df: pd.DataFrame) -> dict:
    """
    Analyse un DataFrame OHLCV et retourne le régime de marché.
    Utilise : ADX, EMA, ATR, Bollinger Bands
    """
    close = df["close"].astype(float)
    high  = df["high"].astype(float)
    low   = df["low"].astype(float)

    # ADX — mesure la force de la tendance (>25 = tendance forte)
    adx_ind  = ta.trend.ADXIndicator(high, low, close, window=14)
    adx      = adx_ind.adx().iloc[-1]
    adx_pos  = adx_ind.adx_pos().iloc[-1]  # DI+
    adx_neg  = adx_ind.adx_neg().iloc[-1]  # DI-

    # EMA pour direction
    ema20 = ta.trend.EMAIndicator(close, window=20).ema_indicator()
    ema50 = ta.trend.EMAIndicator(close, window=50).ema_indicator()

    # ATR — mesure la volatilité
    atr     = ta.volatility.AverageTrueRange(high, low, close, window=14).average_true_range()
    atr_pct = atr.iloc[-1] / close.iloc[-1] * 100  # ATR en % du prix

    # Bollinger Bands — largeur = volatilité
    bb      = ta.volatility.BollingerBands(close, window=20, window_dev=2)
    bb_width= (bb.bollinger_hband().iloc[-1] - bb.bollinger_lband().iloc[-1]) / close.iloc[-1] * 100

    last_close = close.iloc[-1]
    last_ema20 = ema20.iloc[-1]
    last_ema50 = ema50.iloc[-1]

    # Détection de régime
    if atr_pct > 4.0 and bb_width > 8.0:
        regime = Regime.VOLATILE
    elif adx > 25:
        if adx_pos > adx_neg and last_close > last_ema20 > last_ema50:
            regime = Regime.TRENDING_UP
        else:
            regime = Regime.TRENDING_DOWN
    else:
        regime = Regime.RANGE

    return {
        "regime":   regime,
        "adx":      round(adx, 2),
        "adx_pos":  round(adx_pos, 2),
        "adx_neg":  round(adx_neg, 2),
        "atr_pct":  round(atr_pct, 2),
        "bb_width": round(bb_width, 2),
        "ema20":    round(last_ema20, 4),
        "ema50":    round(last_ema50, 4),
    }


def get_regime_label(regime: Regime) -> str:
    return {
        Regime.TRENDING_UP:   "Tendance haussière",
        Regime.TRENDING_DOWN: "Tendance baissière",
        Regime.RANGE:         "Range (oscillation)",
        Regime.VOLATILE:      "Volatilité extrême",
    }[regime]


def get_macro_trend(client) -> str:
    """Tendance BTC 4h pour filtre global."""
    try:
        raw = client.get_klines(symbol="BTCUSDT", interval="4h", limit=50)
        df  = pd.DataFrame(raw, columns=[
            "time","open","high","low","close","volume",
            "close_time","quote_vol","trades","tbb","tbq","ignore"
        ])
        for col in ["open","high","low","close"]:
            df[col] = df[col].astype(float)
        info = detect_regime(df)
        r = info["regime"]
        if r == Regime.TRENDING_UP:   return "bullish"
        if r == Regime.TRENDING_DOWN: return "bearish"
        return "neutral"
    except:
        return "neutral"
