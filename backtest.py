"""
backtest.py — Backtesting de la stratégie de Bob
Lance avec : python backtest.py
Teste la stratégie sur les 6 derniers mois et génère un rapport.
"""

import pandas as pd
import numpy as np
import json
import logging
from datetime import datetime, timedelta
from binance.client import Client
import ta
from regime import detect_regime, Regime

log = logging.getLogger("BACKTEST")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

PAIRS          = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"]
INITIAL_CAP    = 50.0
RISK_PER_TRADE = 0.15
STOP_LOSS      = 0.035
TAKE_PROFIT    = 0.07
RSI_BUY        = 35
RSI_SELL       = 68
MONTHS_BACK    = 6


def load_config():
    with open("config.json") as f:
        return json.load(f)


def fetch_historical(client, symbol: str, months: int = 6) -> pd.DataFrame:
    """Récupère les données historiques 1h sur N mois."""
    end   = datetime.now()
    start = end - timedelta(days=months * 30)
    start_str = start.strftime("%d %b %Y %H:%M:%S")

    klines = client.get_historical_klines(
        symbol, "1h", start_str, limit=1000
    )

    df = pd.DataFrame(klines, columns=[
        "time","open","high","low","close","volume",
        "close_time","quote_vol","trades","tbb","tbq","ignore"
    ])
    for col in ["open","high","low","close","volume"]:
        df[col] = df[col].astype(float)
    df["time"] = pd.to_datetime(df["time"], unit="ms")
    df.set_index("time", inplace=True)
    return df


def backtest_symbol(df: pd.DataFrame, symbol: str) -> dict:
    """
    Simule la stratégie de Bob sur les données historiques d'un symbole.
    """
    close = df["close"]
    high  = df["high"]
    low   = df["low"]
    vol   = df["volume"]

    rsi   = ta.momentum.RSIIndicator(close, window=14).rsi()
    ema9  = ta.trend.EMAIndicator(close, window=9).ema_indicator()
    ema21 = ta.trend.EMAIndicator(close, window=21).ema_indicator()
    adx   = ta.trend.ADXIndicator(high, low, close, window=14).adx()

    capital   = INITIAL_CAP
    position  = None
    trades    = []
    equity    = [capital]

    for i in range(50, len(df)):
        price    = close.iloc[i]
        r        = rsi.iloc[i]
        e9       = ema9.iloc[i]
        e21      = ema21.iloc[i]
        v        = vol.iloc[i]
        v_mean   = vol.iloc[max(0,i-20):i].mean()
        vol_ok   = v > v_mean * 0.8
        adx_val  = adx.iloc[i]

        # Régime simplifié
        is_trending = adx_val > 25

        if position is None:
            # Signal d'achat
            if r < RSI_BUY and e9 > e21 and vol_ok and is_trending:
                qty      = (capital * RISK_PER_TRADE) / price
                entry    = price
                position = {"qty": qty, "entry": entry, "usdt": capital * RISK_PER_TRADE, "idx": i}

        else:
            entry   = position["entry"]
            pnl_pct = (price - entry) / entry

            close_reason = None
            if pnl_pct <= -STOP_LOSS:
                close_reason = "stop_loss"
            elif pnl_pct >= TAKE_PROFIT:
                close_reason = "take_profit"
            elif r > RSI_SELL and e9 < e21:
                close_reason = "signal"

            if close_reason:
                pnl_usdt = position["usdt"] * pnl_pct
                capital += pnl_usdt
                trades.append({
                    "symbol":    symbol,
                    "entry":     entry,
                    "exit":      price,
                    "pnl_pct":   round(pnl_pct * 100, 2),
                    "pnl_usdt":  round(pnl_usdt, 4),
                    "reason":    close_reason,
                    "date":      df.index[i].strftime("%Y-%m-%d"),
                    "hold_bars": i - position["idx"],
                })
                position = None

        equity.append(capital)

    # Statistiques
    if not trades:
        return {"symbol": symbol, "trades": 0, "win_rate": 0,
                "total_pnl": 0, "max_drawdown": 0, "sharpe": 0}

    wins     = [t for t in trades if t["pnl_pct"] > 0]
    losses   = [t for t in trades if t["pnl_pct"] <= 0]
    win_rate = len(wins) / len(trades) * 100

    pnl_series = pd.Series([t["pnl_pct"] for t in trades])
    sharpe     = pnl_series.mean() / pnl_series.std() * np.sqrt(252) if pnl_series.std() > 0 else 0

    eq = pd.Series(equity)
    peak = eq.cummax()
    dd   = ((eq - peak) / peak * 100).min()

    avg_win  = np.mean([t["pnl_pct"] for t in wins])  if wins   else 0
    avg_loss = np.mean([t["pnl_pct"] for t in losses]) if losses else 0
    profit_factor = abs(avg_win / avg_loss) if avg_loss != 0 else 999

    return {
        "symbol":        symbol,
        "trades":        len(trades),
        "win_rate":      round(win_rate, 1),
        "total_pnl_pct": round((capital - INITIAL_CAP) / INITIAL_CAP * 100, 1),
        "final_capital": round(capital, 2),
        "max_drawdown":  round(dd, 1),
        "sharpe":        round(sharpe, 2),
        "avg_win":       round(avg_win, 2),
        "avg_loss":      round(avg_loss, 2),
        "profit_factor": round(profit_factor, 2),
        "best_trade":    max(trades, key=lambda t: t["pnl_pct"]) if trades else None,
        "worst_trade":   min(trades, key=lambda t: t["pnl_pct"]) if trades else None,
        "all_trades":    trades,
    }


def run_backtest():
    cfg    = load_config()
    client = Client(cfg["api_key"], cfg["api_secret"], testnet=cfg.get("testnet", False))

    log.info("="*60)
    log.info(f"  BACKTEST BOB — {MONTHS_BACK} derniers mois")
    log.info(f"  Capital initial : {INITIAL_CAP} USDT")
    log.info(f"  Paires : {', '.join(PAIRS)}")
    log.info("="*60)

    results = []
    for symbol in PAIRS:
        log.info(f"  Analyse {symbol}...")
        try:
            df  = fetch_historical(client, symbol, MONTHS_BACK)
            res = backtest_symbol(df, symbol)
            results.append(res)
            log.info(f"  {symbol}: {res['trades']} trades | Win rate {res['win_rate']}% | PnL {res['total_pnl_pct']:+.1f}% | Drawdown {res['max_drawdown']}% | Sharpe {res['sharpe']}")
        except Exception as e:
            log.error(f"  Erreur {symbol}: {e}")

    # Rapport global
    log.info("\n" + "="*60)
    log.info("  RAPPORT GLOBAL")
    log.info("="*60)
    total_trades = sum(r["trades"] for r in results)
    avg_winrate  = np.mean([r["win_rate"] for r in results if r["trades"] > 0])
    avg_pnl      = np.mean([r["total_pnl_pct"] for r in results if r["trades"] > 0])
    avg_sharpe   = np.mean([r["sharpe"] for r in results if r["trades"] > 0])
    avg_dd       = np.mean([r["max_drawdown"] for r in results if r["trades"] > 0])

    log.info(f"  Total trades   : {total_trades}")
    log.info(f"  Win rate moyen : {avg_winrate:.1f}%")
    log.info(f"  PnL moyen      : {avg_pnl:+.1f}%")
    log.info(f"  Sharpe moyen   : {avg_sharpe:.2f}")
    log.info(f"  Drawdown moyen : {avg_dd:.1f}%")

    # Score global de Bob
    score = 0
    if avg_winrate > 55:  score += 2
    if avg_pnl > 20:      score += 2
    if avg_sharpe > 1.0:  score += 2
    if avg_dd > -20:      score += 2
    if total_trades > 50: score += 2
    log.info(f"\n  Score backtest Bob : {score}/10")

    # Sauvegarde JSON
    with open("backtest_results.json", "w") as f:
        json.dump(results, f, indent=2, default=str)
    log.info("  Résultats sauvegardés dans backtest_results.json")

    return results


if __name__ == "__main__":
    run_backtest()
