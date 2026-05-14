"""
risk.py — Gestion du risque, paliers de croissance, drawdown
Centralise toute la logique de sizing et de protection du capital.
"""

from regime import Regime

GROWTH_TIERS = [
    {"max": 200,   "monthly_rate": 1.00, "label": "Agressif",    "stars": "★★★★"},
    {"max": 500,   "monthly_rate": 0.50, "label": "Modéré",      "stars": "★★★"},
    {"max": 1000,  "monthly_rate": 0.20, "label": "Prudent",     "stars": "★★"},
    {"max": 99999, "monthly_rate": 0.10, "label": "Patrimonial", "stars": "★"},
]

MAX_POSITIONS          = 3      # Max positions simultanées
MAX_DAILY_DRAWDOWN     = 0.08   # -8% = trading suspendu
MAX_CORR_THRESHOLD     = 0.85   # Corrélation max entre paires


def get_growth_tier(capital: float) -> dict:
    for tier in GROWTH_TIERS:
        if capital < tier["max"]:
            return tier
    return GROWTH_TIERS[-1]


def compute_monthly_target(capital: float) -> float:
    tier = get_growth_tier(capital)
    return round(capital * (1 + tier["monthly_rate"]), 2)


def get_prime_tier(day: int) -> dict:
    if day < 15:    return {"label": "PRIME MAXIMALE",      "pct": 1.00, "stars": "★★★"}
    elif day <= 25: return {"label": "PRIME INTERMÉDIAIRE", "pct": 0.75, "stars": "★★"}
    else:           return {"label": "PRIME STANDARD",      "pct": 0.50, "stars": "★"}


def get_risk_profile(day: int, balance: float, monthly_target: float,
                     macro_trend: str, regime: Regime,
                     open_positions: int = 0) -> dict:
    """
    Calcule le profil de risque complet selon tous les paramètres.
    Plus il y a de positions ouvertes, plus on réduit le sizing.
    """
    progress  = balance / monthly_target
    days_left = 31 - day
    tier      = get_growth_tier(balance)

    risk_scales = {
        "Agressif":    {"base": 0.18, "sl": 0.040, "tp": 0.090},
        "Modéré":      {"base": 0.13, "sl": 0.030, "tp": 0.065},
        "Prudent":     {"base": 0.08, "sl": 0.020, "tp": 0.040},
        "Patrimonial": {"base": 0.05, "sl": 0.015, "tp": 0.025},
    }
    scale = risk_scales[tier["label"]]

    # Contexte temporel
    if progress >= 0.88:
        mode = f"Défensif [{tier['label']}]"
        risk, sl, tp, rb, rs = scale["base"]*0.50, scale["sl"]*0.65, scale["tp"]*0.60, 31, 72
    elif progress < 0.50 and day < 8:
        mode = f"Offensif [{tier['label']}]"
        risk, sl, tp, rb, rs = scale["base"]*1.25, scale["sl"]*1.10, scale["tp"]*1.20, 37, 64
    elif days_left <= 4 and progress < 0.85:
        mode = f"Accélération [{tier['label']}]"
        risk, sl, tp, rb, rs = scale["base"]*1.15, scale["sl"]*1.10, scale["tp"]*1.10, 36, 65
    else:
        mode = f"Équilibré [{tier['label']}]"
        risk, sl, tp, rb, rs = scale["base"], scale["sl"], scale["tp"], 34, 68

    # Ajustement régime de marché
    regime_mult = {
        Regime.TRENDING_UP:   1.00,
        Regime.RANGE:         0.80,
        Regime.TRENDING_DOWN: 0.50,
        Regime.VOLATILE:      0.30,
    }.get(regime, 0.75)

    # Ajustement macro BTC
    macro_mult = {"bullish": 1.0, "neutral": 0.80, "bearish": 0.40}[macro_trend]

    # Réduction si plusieurs positions déjà ouvertes
    position_mult = max(1.0 - (open_positions * 0.20), 0.40)

    risk = round(max(risk * regime_mult * macro_mult * position_mult, 0.04), 3)

    tags = []
    if macro_trend != "bullish":  tags.append(f"MACRO {macro_trend.upper()}")
    if regime != Regime.TRENDING_UP: tags.append(f"RÉGIME {regime.value.upper()}")
    if tags: mode += f" [{', '.join(tags)}]"

    return {
        "risk_per_trade": risk,
        "stop_loss":      sl,
        "take_profit":    tp,
        "rsi_buy":        rb,
        "rsi_sell":       rs,
        "mode":           mode,
        "tier":           tier["label"],
        "tier_stars":     tier["stars"],
    }


def check_drawdown(balance: float, balance_sod: float) -> tuple:
    """
    Vérifie si le drawdown journalier est atteint.
    Retourne (bool déclenché, float pct perdu).
    """
    if balance_sod <= 0:
        return False, 0.0
    loss_pct = (balance_sod - balance) / balance_sod
    return loss_pct >= MAX_DAILY_DRAWDOWN, round(loss_pct * 100, 2)


def compute_position_size(balance: float, risk_pct: float,
                           price: float, min_usdt: float = 1.0) -> float:
    """Calcule le montant USDT à engager sur un trade."""
    usdt = balance * risk_pct
    return usdt if usdt >= min_usdt else 0.0


def kelly_criterion(win_rate: float, avg_win: float, avg_loss: float) -> float:
    """
    Fraction de Kelly pour sizing optimal.
    win_rate : 0-1, avg_win et avg_loss en valeur absolue %.
    Retourne le pourcentage optimal du capital à risquer.
    Limité à 25% pour rester conservateur.
    """
    if avg_loss == 0:
        return 0.0
    q = 1 - win_rate
    kelly = (win_rate / avg_loss) - (q / avg_win) if avg_win > 0 else 0
    return round(min(max(kelly, 0), 0.25), 3)
