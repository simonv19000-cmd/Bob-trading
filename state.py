"""
state.py — État persistant de Bob
Sauvegarde et charge l'état complet entre les sessions.
"""

import json
import os
from datetime import date

STATE_FILE = "bob_state.json"


def default_state() -> dict:
    today = str(date.today())
    return {
        "current_month":          1,
        "month_start_date":       today,
        "capital_start_of_month": 50.0,
        "capital_start_of_day":   50.0,
        "last_known_balance":     50.0,
        "last_day_reset":         today,
        "waiting_validation":     False,
        "annual_start_date":      today,
        "monthly_history":        [],
        "total_injected":         0.0,
        "opportunities_taken":    0,
        "opportunities_pnl":      0.0,
        "shorts_taken":           0,
        "shorts_pnl":             0.0,
        "total_trades":           0,
        "winning_trades":         0,
        "day_trades":             [],
        "week_trades":            [],
        "drawdown_days":          0,
        "last_weekly_report":     today,
        "backtest_score":         None,
    }


def load() -> dict:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as f:
            saved = json.load(f)
        base = default_state()
        base.update(saved)
        return base
    return default_state()


def save(state: dict):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def record_trade(state: dict, symbol: str, pnl_pct: float,
                 pnl_usdt: float, trade_type: str = "normal"):
    state["total_trades"] += 1
    if pnl_pct > 0:
        state["winning_trades"] += 1

    trade = {
        "symbol":   symbol,
        "pnl_pct":  round(pnl_pct, 4),
        "usdt":     round(pnl_usdt, 4),
        "type":     trade_type,
        "date":     str(date.today()),
    }
    state["day_trades"].append(trade)
    state["week_trades"].append(trade)


def reset_day_trades(state: dict):
    state["day_trades"] = []


def reset_week_trades(state: dict):
    state["week_trades"] = []


def get_win_rate(state: dict) -> float:
    if state["total_trades"] == 0:
        return 0.0
    return round(state["winning_trades"] / state["total_trades"] * 100, 1)


def detect_injection(current: float, last_known: float,
                     threshold: float = 5.0) -> float:
    delta = current - last_known
    return delta if delta > threshold else 0.0
