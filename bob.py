"""
BOB FINAL — Trading Bot Crypto | Binance
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Architecture modulaire complète :
  - Stratégie multi-timeframe (1h + 15m + 5m)
  - Détecteur de régime de marché (ADX + Bollinger)
  - Gestion corrélation entre paires
  - Score d'opportunités multicritère (flair)
  - Short selling en régime baissier
  - Backtesting sur données historiques
  - Rapports email quotidien + hebdomadaire
  - Paliers de croissance adaptatifs
  - Protection drawdown journalier
  - Vision annuelle 50€ → 500€

Commandes :
  python bob.py              → démarre / reprend
  python bob.py --valider    → valide objectif mensuel
  python bob.py --saisir     → confirme une opportunité exceptionnelle
  python bob.py --ignorer    → annule une opportunité exceptionnelle
  python bob.py --bilan      → historique annuel
  python bob.py --backtest   → lance le backtest
"""

import time
import logging
import json
import os
import sys
from datetime import datetime, date
from binance.client import Client
from binance.exceptions import BinanceAPIException
import pandas as pd

import state   as S
import risk    as R
import regime  as REG
import strategy as STRAT
import opportunity as OPP
import correlation as CORR
import short   as SHORT
from notifications import (
    send_daily_report, send_weekly_report,
    alert_opportunity, alert_objective_reached,
    alert_drawdown
)

LOG_FILE    = "bob.log"
ALERT_FILE  = "OPPORTUNITE.txt"
CONFIG_FILE = "config.json"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
    ]
)
log = logging.getLogger("BOB")

PAIRS          = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"]
TRADE_INTERVAL = 300   # 5 minutes
ALERT_WAIT_S   = 900   # 15 minutes


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  CONFIG & CLIENT
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def load_config() -> dict:
    if not os.path.exists(CONFIG_FILE):
        raise FileNotFoundError(f"{CONFIG_FILE} introuvable.")
    with open(CONFIG_FILE) as f:
        return json.load(f)

def get_client(cfg) -> Client:
    return Client(cfg["api_key"], cfg["api_secret"], testnet=cfg.get("testnet", False))

def get_usdt_balance(client) -> float:
    return float(client.get_asset_balance(asset="USDT")["free"])


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  HELPERS TRADING
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def get_symbol_info(client, symbol):
    for f in client.get_symbol_info(symbol)["filters"]:
        if f["filterType"] == "LOT_SIZE":
            return float(f["stepSize"]), float(f["minQty"])
    return 0.001, 0.001

def round_qty(qty, step):
    p = len(str(step).rstrip("0").split(".")[-1]) if "." in str(step) else 0
    return round(qty - (qty % step), p)

def place_buy(client, symbol, usdt_amount, price):
    step, min_qty = get_symbol_info(client, symbol)
    qty = round_qty(usdt_amount / price, step)
    if qty < min_qty:
        return None
    try:
        order = client.order_market_buy(symbol=symbol, quantity=qty)
        log.info(f"  ACHAT {symbol} | qty={qty} | ~{usdt_amount:.2f} USDT")
        return order
    except BinanceAPIException as e:
        log.error(f"  Erreur achat {symbol}: {e}")
        return None

def place_sell(client, symbol, qty):
    try:
        order = client.order_market_sell(symbol=symbol, quantity=qty)
        log.info(f"  VENTE {symbol} | qty={qty}")
        return order
    except BinanceAPIException as e:
        log.error(f"  Erreur vente {symbol}: {e}")
        return None

def get_open_qty(client, symbol):
    asset = symbol.replace("USDT", "")
    bal   = client.get_asset_balance(asset=asset)
    return float(bal["free"]) if bal else 0.0

def close_all(client, positions):
    for sym, pos in list(positions.items()):
        if pos.get("type") == "short":
            SHORT.close_short(client, sym, pos["qty"])
        else:
            place_sell(client, sym, pos["qty"])
    positions.clear()


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  NOTIFICATIONS OBJECTIF
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def notify_objective(balance, day, month, monthly_target, bob_state):
    prime = R.get_prime_tier(day)
    tier  = R.get_growth_tier(balance)
    msg   = f"""
╔══════════════════════════════════════════════════════╗
║       OBJECTIF MENSUEL ATTEINT — BOB S'ARRÊTE        ║
╠══════════════════════════════════════════════════════╣
  Mois {month} | {balance:.2f} USDT | Jour {day}/31
  Objectif était : {monthly_target:.2f} USDT
  Prime : {prime['label']} {prime['stars']}
  Palier : {tier['label']} {tier['stars']}
  Win rate global : {S.get_win_rate(bob_state):.1f}%
  Lance : python bob.py --valider
╚══════════════════════════════════════════════════════╝"""
    log.info(msg)
    with open("VALIDATION_REQUISE.txt", "w") as f:
        f.write(msg)
        f.write(f"\nDate : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    alert_objective_reached(balance, day, month, prime["label"], prime["pct"])


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  VALIDATION
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def handle_validation(cfg, bob_state):
    client  = get_client(cfg)
    balance = get_usdt_balance(client)
    month   = bob_state["current_month"]
    day     = (date.today() - date.fromisoformat(bob_state["month_start_date"])).days + 1
    prime   = R.get_prime_tier(day)
    tier    = R.get_growth_tier(balance)

    log.info("═"*55)
    log.info(f"  VALIDATION — Mois {month} confirmé | {balance:.2f} USDT")

    bob_state["monthly_history"].append({
        "month": month, "capital_end": round(balance, 2),
        "day_reached": day, "prime": prime["label"],
        "palier": tier["label"], "objectif_atteint": True,
        "win_rate": S.get_win_rate(bob_state),
    })
    bob_state.update({
        "current_month":          month + 1,
        "month_start_date":       str(date.today()),
        "capital_start_of_month": balance,
        "capital_start_of_day":   balance,
        "last_known_balance":     balance,
        "last_day_reset":         str(date.today()),
        "waiting_validation":     False,
    })
    S.save(bob_state)

    for f in ["VALIDATION_REQUISE.txt", ALERT_FILE]:
        if os.path.exists(f): os.remove(f)

    log.info(f"  Mois {month+1} démarre.")
    log.info("═"*55)
    run_month(cfg, client, bob_state)


def handle_saisir(cfg, bob_state):
    if not os.path.exists(ALERT_FILE):
        log.info("  Aucune alerte en attente."); return
    with open(ALERT_FILE) as f:
        lines = f.readlines()
    opp = None
    for line in lines:
        if line.startswith("__opp_data__:"):
            opp = json.loads(line.split(":",1)[1])
    if not opp:
        log.info("  Données d'opportunité introuvables."); return

    client    = get_client(cfg)
    balance   = get_usdt_balance(client)
    positions = {}
    _execute_opportunity(client, opp, balance, positions, bob_state)
    S.save(bob_state)
    log.info("  Opportunité saisie. Bob reprend.")
    run_month(cfg, client, bob_state)

def handle_ignorer():
    if os.path.exists(ALERT_FILE): os.remove(ALERT_FILE)
    log.info("  Opportunité annulée. Bob reprend.")


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  EXÉCUTION OPPORTUNITÉ
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def _execute_opportunity(client, opp, balance, positions, bob_state):
    symbol   = opp["symbol"]
    score    = opp["score"]
    price    = opp["price"]
    risk_pct = OPP.OPP_MAX_RISK * min(score / 10.0, 1.0)
    usdt     = round(balance * risk_pct, 2)
    tp       = 0.12 if score >= OPP.SCORE_EXCEPTIONNEL else 0.08

    order = place_buy(client, symbol, usdt, price)
    if order:
        qty = get_open_qty(client, symbol)
        positions[symbol] = {
            "qty": qty, "entry": price,
            "stop_loss": 0.035, "take_profit": tp,
            "type": "opportunite", "score": score,
        }
        bob_state["opportunities_taken"] += 1
        S.save(bob_state)
        log.info(f"  OPP EXÉCUTÉE {symbol} | score={score} | TP={tp*100:.0f}%")

    if os.path.exists(ALERT_FILE): os.remove(ALERT_FILE)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  RAPPORTS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def maybe_send_daily(bob_state, balance, macro_trend, profile_mode):
    today = str(date.today())
    if bob_state.get("last_daily_report") == today:
        return
    day_trades = bob_state.get("day_trades", [])
    daily_pnl  = sum(t["usdt"] for t in day_trades)
    opp_today  = next((t for t in day_trades if t.get("type") == "opportunite"), None)
    monthly_t  = R.compute_monthly_target(bob_state["capital_start_of_month"])
    bob_state["monthly_target"] = monthly_t
    send_daily_report(bob_state, day_trades, balance, daily_pnl, macro_trend, profile_mode, opp_today)
    S.reset_day_trades(bob_state)
    bob_state["last_daily_report"] = today
    S.save(bob_state)


def maybe_send_weekly(bob_state, balance):
    today = str(date.today())
    if bob_state.get("last_weekly_report") == today:
        return
    if date.today().weekday() != 0:  # lundi seulement
        return

    week_trades = bob_state.get("week_trades", [])
    week_pnl    = sum(t["usdt"] for t in week_trades)
    best  = max(week_trades, key=lambda t: t["pnl_pct"]) if week_trades else None
    worst = min(week_trades, key=lambda t: t["pnl_pct"]) if week_trades else None
    opp_count = sum(1 for t in week_trades if t.get("type") == "opportunite")

    send_weekly_report(
        bob_state, week_trades, balance, week_pnl,
        best, worst, opp_count, bob_state.get("drawdown_days", 0)
    )
    S.reset_week_trades(bob_state)
    bob_state["last_weekly_report"] = today
    bob_state["drawdown_days"]      = 0
    S.save(bob_state)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  BOUCLE PRINCIPALE
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def run_month(cfg, client, bob_state):
    capital_start  = bob_state["capital_start_of_month"]
    monthly_target = R.compute_monthly_target(capital_start)
    current_month  = bob_state["current_month"]
    month_start    = date.fromisoformat(bob_state["month_start_date"])
    growth_t       = R.get_growth_tier(capital_start)

    positions      = {}
    cycle          = 0
    dd_suspended   = False
    pending_opp    = None
    pending_time   = None
    opp_cooldown   = 0

    # Caches rafraîchis périodiquement
    macro_cache    = {"trend": "neutral", "regime": REG.Regime.RANGE}
    corr_matrix    = pd.DataFrame()

    log.info("═"*55)
    log.info(f"  BOB FINAL | Mois {current_month}/12 | {capital_start:.2f} → {monthly_target:.2f} USDT")
    log.info(f"  Palier : {growth_t['label']} {growth_t['stars']}")
    log.info("═"*55)

    while True:
        cycle  += 1
        today   = date.today()
        day     = (today - month_start).days + 1
        balance = get_usdt_balance(client)

        # ── Injection silencieuse ─────────────────────────────────────────────
        inj = S.detect_injection(balance, bob_state["last_known_balance"])
        if inj > 0:
            bob_state["total_injected"]   += inj
            bob_state["last_known_balance"] = balance
            monthly_target = R.compute_monthly_target(balance)
            log.info(f"  +{inj:.2f} USDT externes détectés → nouvel objectif : {monthly_target:.2f} USDT")
            S.save(bob_state)

        # ── Reset journalier ──────────────────────────────────────────────────
        if str(today) != bob_state.get("last_day_reset"):
            maybe_send_daily(bob_state, balance,
                             macro_cache["trend"], "—")
            bob_state["capital_start_of_day"] = balance
            bob_state["last_day_reset"]        = str(today)
            bob_state["last_known_balance"]    = balance
            dd_suspended                       = False
            S.save(bob_state)
            log.info(f"  Jour {day}/31 | {balance:.2f} USDT | Obj : {monthly_target:.2f}")

        # ── Rapport hebdomadaire ──────────────────────────────────────────────
        maybe_send_weekly(bob_state, balance)

        # ── Drawdown ──────────────────────────────────────────────────────────
        if not dd_suspended:
            triggered, loss_pct = R.check_drawdown(balance, bob_state["capital_start_of_day"])
            if triggered:
                dd_suspended = True
                bob_state["drawdown_days"] = bob_state.get("drawdown_days", 0) + 1
                close_all(client, positions)
                alert_drawdown(balance, loss_pct, day)
                S.save(bob_state)

        if dd_suspended:
            time.sleep(TRADE_INTERVAL)
            continue

        # ── Objectif mensuel atteint ──────────────────────────────────────────
        if balance >= monthly_target:
            close_all(client, positions)
            bob_state["waiting_validation"] = True
            S.save(bob_state)
            notify_objective(balance, day, current_month, monthly_target, bob_state)
            sys.exit(0)

        # ── Fin de mois ───────────────────────────────────────────────────────
        if day > 31:
            close_all(client, positions)
            log.info(f"  Mois {current_month} terminé | {balance:.2f} / {monthly_target:.2f} USDT")
            bob_state["monthly_history"].append({
                "month": current_month, "capital_end": round(balance, 2),
                "capital_target": monthly_target, "objectif_atteint": False,
                "palier": growth_t["label"],
            })
            bob_state.update({
                "current_month":          current_month + 1,
                "month_start_date":       str(today),
                "capital_start_of_month": balance,
                "capital_start_of_day":   balance,
                "last_known_balance":     balance,
                "last_day_reset":         str(today),
            })
            S.save(bob_state)
            run_month(cfg, client, bob_state)
            return

        # ── Refresh macro + régime (toutes les 30 min) ────────────────────────
        if cycle % 6 == 1:
            macro_cache["trend"]  = REG.get_macro_trend(client)
            df_btc = STRAT.get_klines(client, "BTCUSDT", "1h", 100)
            regime_info           = REG.detect_regime(df_btc)
            macro_cache["regime"] = regime_info["regime"]

            if cycle % 24 == 1:
                log.info(f"  Macro : {macro_cache['trend'].upper()} | Régime : {REG.get_regime_label(macro_cache['regime'])}")

        # ── Refresh corrélation (toutes les 2h) ───────────────────────────────
        if cycle % 24 == 1:
            corr_matrix = CORR.compute_correlation_matrix(client, PAIRS)

        macro_trend = macro_cache["trend"]
        regime      = macro_cache["regime"]

        # ── Profil de risque ──────────────────────────────────────────────────
        profile = R.get_risk_profile(
            day, balance, monthly_target, macro_trend, regime,
            open_positions=len(positions)
        )

        # ── Basculement de palier ─────────────────────────────────────────────
        new_tier = R.get_growth_tier(balance)
        if new_tier["label"] != growth_t["label"]:
            log.info(f"  PALIER : {growth_t['label']} → {new_tier['label']} {new_tier['stars']}")
            growth_t       = new_tier
            monthly_target = R.compute_monthly_target(balance)

        # ── SCAN OPPORTUNITÉS (toutes les 15 min) ─────────────────────────────
        if opp_cooldown <= 0 and cycle % 3 == 0:
            excluded = list(positions.keys())
            opps     = OPP.scan_opportunities(client, PAIRS, macro_trend, regime, excluded)

            for opp in opps:
                if opp["score"] >= OPP.SCORE_EXCEPTIONNEL:
                    if pending_opp is None:
                        pending_opp  = opp
                        pending_time = datetime.now()
                        alert_opportunity(opp, balance, "exceptionnel")
                        with open(ALERT_FILE, "w") as f:
                            f.write(f"__opp_data__:{json.dumps(opp)}\n")
                            f.write(f"__balance__:{balance}\n")
                            f.write(f"Timestamp : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                    else:
                        elapsed = (datetime.now() - pending_time).total_seconds()
                        if elapsed >= ALERT_WAIT_S:
                            fresh = OPP.compute_opportunity_score(client, pending_opp["symbol"], macro_trend, regime)
                            if fresh["score"] >= OPP.SCORE_AUTONOME:
                                _execute_opportunity(client, fresh, balance, positions, bob_state)
                            pending_opp   = None
                            opp_cooldown  = 36
                    break

                elif opp["score"] >= OPP.SCORE_AUTONOME:
                    can, reason = CORR.can_open_position(opp["symbol"], positions, corr_matrix)
                    if can and len(positions) < R.MAX_POSITIONS:
                        _execute_opportunity(client, opp, balance, positions, bob_state)
                        alert_opportunity(opp, balance, "autonome")
                        opp_cooldown = 24
                    break

        if opp_cooldown > 0:
            opp_cooldown -= 1

        # ── TRADING NORMAL ────────────────────────────────────────────────────
        for symbol in PAIRS:
            try:
                sig = STRAT.get_signal(client, symbol, regime,
                                        profile["rsi_buy"], profile["rsi_sell"])
                price = sig["price"]
                if price == 0:
                    continue

                # ── Gestion positions ouvertes ─────────────────────────────────
                if symbol in positions:
                    pos     = positions[symbol]
                    ptype   = pos.get("type", "normal")
                    sl      = pos.get("stop_loss",  profile["stop_loss"])
                    tp      = pos.get("take_profit", profile["take_profit"])

                    if ptype == "short":
                        should_close, reason = SHORT.should_close_short(
                            pos["entry"], price, pos.get("leverage", 2), sl, tp
                        )
                        if should_close:
                            log.info(f"  {reason}")
                            pnl = SHORT.get_short_pnl(pos["entry"], price, pos.get("leverage",2))
                            SHORT.close_short(client, symbol, pos["qty"])
                            S.record_trade(bob_state, symbol, pnl, pnl * pos["usdt"], "short")
                            bob_state["shorts_pnl"] += pnl
                            del positions[symbol]
                            bob_state["last_known_balance"] = get_usdt_balance(client)
                            S.save(bob_state)
                    else:
                        pnl_pct = (price - pos["entry"]) / pos["entry"]
                        reason  = None
                        if pnl_pct <= -sl:    reason = f"STOP-LOSS {pnl_pct*100:.1f}%"
                        elif pnl_pct >= tp:   reason = f"TAKE-PROFIT +{pnl_pct*100:.1f}%"
                        elif sig["sell"] and ptype != "opportunite": reason = f"SIGNAL VENTE RSI={sig['rsi_5m']}"

                        if reason:
                            log.info(f"  {reason} {symbol}")
                            place_sell(client, symbol, pos["qty"])
                            pnl_usdt = pos.get("usdt_invested", balance * profile["risk_per_trade"]) * pnl_pct
                            S.record_trade(bob_state, symbol, pnl_pct, pnl_usdt, ptype)
                            del positions[symbol]
                            bob_state["last_known_balance"] = get_usdt_balance(client)
                            S.save(bob_state)

                # ── Nouvelles positions ────────────────────────────────────────
                elif len(positions) < R.MAX_POSITIONS:

                    # Short en régime baissier
                    if (SHORT.is_short_enabled(regime, macro_trend) and
                            SHORT.get_short_signal(sig, regime) and
                            f"{symbol}_short" not in positions):
                        usdt = R.compute_position_size(balance, profile["risk_per_trade"] * 0.7, price)
                        if usdt > 1.0:
                            pos_info = SHORT.open_short(client, symbol, usdt, price)
                            if pos_info:
                                pos_info["usdt_invested"] = usdt
                                positions[f"{symbol}_short"] = pos_info
                                bob_state["shorts_taken"] += 1
                                S.save(bob_state)

                    # Long normal
                    elif sig["buy"] and symbol not in positions:
                        can, reason = CORR.can_open_position(symbol, positions, corr_matrix)
                        if not can:
                            log.info(f"  {symbol} ignoré : {reason}")
                            continue
                        usdt = R.compute_position_size(balance, profile["risk_per_trade"], price)
                        if usdt < 1.0:
                            continue
                        if sig["strong_buy"]:
                            usdt = min(usdt * 1.3, balance * 0.25)
                            log.info(f"  SIGNAL FORT {symbol} — sizing +30%")
                        order = place_buy(client, symbol, usdt, price)
                        if order:
                            qty = get_open_qty(client, symbol)
                            positions[symbol] = {
                                "qty": qty, "entry": price,
                                "stop_loss": profile["stop_loss"],
                                "take_profit": profile["take_profit"],
                                "type": "normal",
                                "usdt_invested": usdt,
                            }
                            bob_state["last_known_balance"] = get_usdt_balance(client)
                            S.save(bob_state)

            except Exception as e:
                log.error(f"  Erreur {symbol}: {e}")
                continue

        # ── Log périodique ────────────────────────────────────────────────────
        if cycle % 3 == 1:
            pct  = ((balance - capital_start) / capital_start) * 100
            prog = (balance / monthly_target) * 100
            log.info(
                f"  C{cycle} | J{day} | {balance:.2f} USDT ({pct:+.1f}%) | "
                f"{prog:.0f}% obj | {profile['mode'][:40]}"
            )

        if cycle % 12 == 0:
            prime = R.get_prime_tier(day)
            log.info("─"*55)
            log.info(f"  BILAN | Mois {current_month} | Jour {day:02d}/31")
            log.info(f"  Capital        : {balance:.2f} USDT")
            log.info(f"  Objectif mois  : {(balance/monthly_target)*100:.1f}% → {monthly_target:.2f}")
            log.info(f"  Palier         : {growth_t['label']} {growth_t['stars']}")
            log.info(f"  Régime         : {REG.get_regime_label(regime)}")
            log.info(f"  Macro          : {macro_trend.upper()}")
            log.info(f"  Positions      : {len(positions)} | Max : {R.MAX_POSITIONS}")
            log.info(f"  Win rate       : {S.get_win_rate(bob_state):.1f}%")
            log.info(f"  Opportunités   : {bob_state['opportunities_taken']} saisies")
            log.info(f"  Shorts         : {bob_state['shorts_taken']} pris")
            log.info(f"  Prime si obj   : {prime['label']} {prime['stars']}")
            log.info("─"*55)

        time.sleep(TRADE_INTERVAL)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  POINT D'ENTRÉE
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def main():
    cfg       = load_config()
    bob_state = S.load()

    if "--valider"  in sys.argv: handle_validation(cfg, bob_state); return
    if "--saisir"   in sys.argv: handle_saisir(cfg, bob_state); return
    if "--ignorer"  in sys.argv: handle_ignorer(); return
    if "--backtest" in sys.argv:
        from backtest import run_backtest
        results = run_backtest()
        if results:
            avg_wr = sum(r["win_rate"] for r in results) / len(results)
            score  = int(avg_wr / 10)
            bob_state["backtest_score"] = score
            S.save(bob_state)
        return
    if "--bilan" in sys.argv:
        log.info("═"*55)
        log.info("  BILAN ANNUEL BOB")
        for m in bob_state.get("monthly_history", []):
            s = "✓" if m.get("objectif_atteint") else "✗"
            log.info(f"  M{m['month']:02d} | {m['capital_end']:.2f}€ | {m['palier']} | {m.get('prime','—')} {s}")
        log.info(f"  Win rate global  : {S.get_win_rate(bob_state):.1f}%")
        log.info(f"  Opportunités     : {bob_state['opportunities_taken']}")
        log.info(f"  Shorts           : {bob_state['shorts_taken']}")
        log.info(f"  Capital injecté  : +{bob_state['total_injected']:.2f} USDT")
        log.info("═"*55)
        return

    log.info("═"*55)
    log.info("  BOB FINAL — Architecture complète")
    log.info("  Multi-TF | Régime | Corrélation | Short | Flair")
    log.info(f"  Mode : {'TESTNET' if cfg.get('testnet') else 'RÉEL ⚠️'}")
    log.info("  python bob.py --backtest   → teste la stratégie d'abord")
    log.info("  python bob.py --valider    → valide objectif mensuel")
    log.info("  python bob.py --saisir     → confirme opportunité")
    log.info("  python bob.py --ignorer    → annule opportunité")
    log.info("  python bob.py --bilan      → historique annuel")
    log.info("═"*55)

    client = get_client(cfg)
    run_month(cfg, client, bob_state)


if __name__ == "__main__":
    main()
