"""
opportunity.py — Détection d'opportunités exceptionnelles
Score multicritère 0-10. Bob agit selon le niveau du score.
"""

import logging
import pandas as pd
import ta
from regime import Regime

log = logging.getLogger("BOB")

SCORE_AUTONOME     = 7.0
SCORE_EXCEPTIONNEL = 9.0
OPP_MAX_RISK       = 0.40
OPP_COOLDOWN_MIN   = 120   # minutes entre deux scans d'opportunité


def compute_opportunity_score(client, symbol: str, macro_trend: str,
                               regime: Regime) -> dict:
    """Score de 0 à 10 basé sur la convergence de signaux rares."""
    try:
        raw = client.get_klines(symbol=symbol, interval="15m", limit=200)
        df  = pd.DataFrame(raw, columns=[
            "time","open","high","low","close","volume",
            "close_time","quote_vol","trades","tbb","tbq","ignore"
        ])
        for col in ["open","high","low","close","volume"]:
            df[col] = df[col].astype(float)

        close = df["close"]
        vol   = df["volume"]
        high  = df["high"]
        low   = df["low"]

        rsi    = ta.momentum.RSIIndicator(close, window=14).rsi()
        ema9   = ta.trend.EMAIndicator(close, window=9).ema_indicator()
        ema21  = ta.trend.EMAIndicator(close, window=21).ema_indicator()
        ema200 = ta.trend.EMAIndicator(close, window=200).ema_indicator()
        stoch  = ta.momentum.StochasticOscillator(high, low, close, window=14)

        last_rsi   = rsi.iloc[-1]
        last_close = close.iloc[-1]
        last_vol   = vol.iloc[-1]
        avg_vol    = vol.rolling(20).mean().iloc[-1]
        stoch_k    = stoch.stoch().iloc[-1]

        score   = 0.0
        reasons = []

        # RSI survendu
        if last_rsi < 25:
            score += 3.0; reasons.append(f"RSI extrêmement survendu ({last_rsi:.1f})")
        elif last_rsi < 30:
            score += 2.5; reasons.append(f"RSI très survendu ({last_rsi:.1f})")
        elif last_rsi < 35:
            score += 1.5; reasons.append(f"RSI survendu ({last_rsi:.1f})")

        # Stochastique survendu
        if stoch_k < 20:
            score += 1.0; reasons.append(f"Stochastique survendu ({stoch_k:.1f})")

        # Croisement EMA haussier récent
        for i in range(-4, -1):
            if ema9.iloc[i-1] < ema21.iloc[i-1] and ema9.iloc[i] >= ema21.iloc[i]:
                score += 2.0; reasons.append("Croisement EMA haussier récent")
                break

        # Volume spike
        if avg_vol > 0:
            ratio = last_vol / avg_vol
            if ratio > 3.0:
                score += 2.5; reasons.append(f"Volume exceptionnel x{ratio:.1f}")
            elif ratio > 2.0:
                score += 2.0; reasons.append(f"Volume spike x{ratio:.1f}")
            elif ratio > 1.5:
                score += 1.0; reasons.append(f"Volume élevé x{ratio:.1f}")

        # Momentum long terme
        if last_close > ema200.iloc[-1]:
            score += 1.5; reasons.append("Prix au-dessus EMA200")

        # Macro
        if macro_trend == "bullish":
            score += 1.0; reasons.append("Macro BTC bullish")
        elif macro_trend == "bearish":
            score -= 2.5; reasons.append("Macro BTC bearish (pénalité)")

        # Régime favorable
        if regime == Regime.TRENDING_UP:
            score += 0.5; reasons.append("Régime haussier")
        elif regime == Regime.VOLATILE:
            score -= 1.5; reasons.append("Régime volatile (pénalité)")

        # Bougie englobante haussière
        o1, c1 = df["open"].iloc[-2], df["close"].iloc[-2]
        o2, c2 = df["open"].iloc[-1], df["close"].iloc[-1]
        if c1 < o1 and c2 > o2 and c2 > o1 and o2 < c1:
            score += 1.5; reasons.append("Bougie englobante haussière")

        # Divergence RSI/prix
        if (close.iloc[-1] < close.iloc[-6] and
                rsi.iloc[-1] > rsi.iloc[-6] and last_rsi < 45):
            score += 1.0; reasons.append("Divergence haussière RSI/prix")

        score = round(max(0, min(10, score)), 1)

        return {
            "symbol":  symbol,
            "score":   score,
            "rsi":     round(last_rsi, 2),
            "price":   last_close,
            "reasons": reasons,
            "level":   "exceptionnel" if score >= SCORE_EXCEPTIONNEL
                       else "fort" if score >= SCORE_AUTONOME
                       else "normal",
        }

    except Exception as e:
        log.error(f"  Score {symbol}: {e}")
        return {"symbol": symbol, "score": 0, "rsi": 50,
                "price": 0, "reasons": [], "level": "normal"}


def scan_opportunities(client, pairs: list, macro_trend: str,
                        regime: Regime, excluded: list = None) -> list:
    """
    Scanne toutes les paires et retourne les opportunités triées par score.
    excluded = paires déjà en position, à ignorer.
    """
    excluded = excluded or []
    results  = []

    for symbol in pairs:
        if symbol in excluded:
            continue
        opp = compute_opportunity_score(client, symbol, macro_trend, regime)
        if opp["score"] >= SCORE_AUTONOME:
            results.append(opp)
            log.info(f"  Opportunité détectée : {symbol} score={opp['score']}/10 [{opp['level']}]")

    return sorted(results, key=lambda x: x["score"], reverse=True)
