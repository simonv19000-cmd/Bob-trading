"""
correlation.py — Gestion de la corrélation entre paires
Évite d'ouvrir plusieurs positions très corrélées simultanément.
Corrélation > 0.85 = trop similaires, on évite de doubler le risque.
"""

import pandas as pd
import numpy as np


def compute_correlation_matrix(client, pairs: list, interval="1h", limit=48) -> pd.DataFrame:
    """
    Calcule la matrice de corrélation des rendements entre toutes les paires.
    """
    returns = {}
    for symbol in pairs:
        try:
            raw = client.get_klines(symbol=symbol, interval=interval, limit=limit)
            df  = pd.DataFrame(raw, columns=[
                "time","open","high","low","close","volume",
                "close_time","quote_vol","trades","tbb","tbq","ignore"
            ])
            close = df["close"].astype(float)
            returns[symbol] = close.pct_change().dropna()
        except:
            pass

    if len(returns) < 2:
        return pd.DataFrame()

    df_ret = pd.DataFrame(returns)
    return df_ret.corr()


def get_correlated_pairs(corr_matrix: pd.DataFrame, threshold=0.85) -> list:
    """
    Retourne les paires de symboles trop corrélés (corrélation > threshold).
    """
    pairs = []
    cols  = corr_matrix.columns.tolist()
    for i in range(len(cols)):
        for j in range(i+1, len(cols)):
            val = corr_matrix.iloc[i, j]
            if abs(val) > threshold:
                pairs.append((cols[i], cols[j], round(val, 3)))
    return pairs


def can_open_position(symbol: str, open_positions: dict,
                       corr_matrix: pd.DataFrame, threshold=0.85) -> tuple:
    """
    Vérifie si Bob peut ouvrir une position sur `symbol`
    sans trop de corrélation avec les positions déjà ouvertes.
    Retourne (bool, raison).
    """
    if corr_matrix.empty or symbol not in corr_matrix.columns:
        return True, "Matrice indisponible — autorisation par défaut"

    for open_sym in open_positions:
        if open_sym == symbol:
            continue
        if open_sym not in corr_matrix.columns:
            continue
        corr_val = corr_matrix.loc[symbol, open_sym]
        if abs(corr_val) > threshold:
            return False, f"Trop corrélé avec {open_sym} ({corr_val:.2f})"

    return True, "OK"


def get_least_correlated(candidates: list, open_positions: dict,
                          corr_matrix: pd.DataFrame) -> str:
    """
    Parmi une liste de candidats, retourne celui le moins corrélé
    avec les positions déjà ouvertes.
    """
    if not open_positions or corr_matrix.empty:
        return candidates[0] if candidates else None

    scores = {}
    for sym in candidates:
        if sym not in corr_matrix.columns:
            scores[sym] = 0.0
            continue
        total_corr = sum(
            abs(corr_matrix.loc[sym, o])
            for o in open_positions
            if o in corr_matrix.columns and o != sym
        )
        scores[sym] = total_corr

    return min(scores, key=scores.get)
