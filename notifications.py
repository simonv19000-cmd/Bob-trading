"""
BOB — Module Notifications & Rapports
Rapport quotidien : court, envoyé chaque soir
Rapport hebdomadaire : détaillé, envoyé chaque lundi matin
Alertes immédiates : opportunité, objectif atteint, drawdown, stop-loss
"""

import smtplib
import json
import os
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime, date


def load_notif_config():
    if not os.path.exists("config.json"):
        return {}
    with open("config.json") as f:
        cfg = json.load(f)
    return cfg.get("notifications", {})


def send_email(subject, html_body, text_body=None):
    cfg = load_notif_config()
    if not cfg.get("enabled", False):
        return

    sender   = cfg["gmail_address"]
    password = cfg["gmail_app_password"]
    receiver = cfg.get("recipient", sender)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = f"Bob le bot <{sender}>"
    msg["To"]      = receiver

    if text_body:
        msg.attach(MIMEText(text_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(sender, password)
            server.sendmail(sender, receiver, msg.as_string())
    except Exception as e:
        print(f"  Erreur envoi email : {e}")


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  STYLES COMMUNS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

BASE_STYLE = """
<style>
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
         background: #f5f5f0; margin: 0; padding: 24px; color: #1a1a1a; }
  .card { background: #fff; border-radius: 12px; padding: 24px;
          max-width: 560px; margin: 0 auto 16px;
          border: 1px solid #e8e8e4; }
  .header { text-align: center; padding: 20px 0 8px; }
  .bob-name { font-size: 13px; font-weight: 500; color: #888;
              letter-spacing: 0.06em; text-transform: uppercase; }
  .title { font-size: 22px; font-weight: 500; color: #1a1a1a; margin: 6px 0 0; }
  .date  { font-size: 13px; color: #aaa; margin-top: 4px; }
  .metric-row { display: flex; gap: 12px; margin: 16px 0; }
  .metric { flex: 1; background: #f8f8f5; border-radius: 8px;
            padding: 12px 14px; }
  .metric-label { font-size: 11px; color: #999; margin-bottom: 4px; }
  .metric-value { font-size: 20px; font-weight: 500; color: #1a1a1a; }
  .metric-sub   { font-size: 12px; color: #aaa; margin-top: 2px; }
  .positive { color: #1D9E75; }
  .negative { color: #E24B4A; }
  .neutral  { color: #888; }
  .badge { display: inline-block; font-size: 11px; font-weight: 500;
           padding: 3px 10px; border-radius: 6px; }
  .badge-green  { background: #EAF3DE; color: #3B6D11; }
  .badge-amber  { background: #FAEEDA; color: #854F0B; }
  .badge-red    { background: #FCEBEB; color: #A32D2D; }
  .badge-blue   { background: #E6F1FB; color: #185FA5; }
  .badge-gray   { background: #F1EFE8; color: #5F5E5A; }
  .section-title { font-size: 11px; font-weight: 500; color: #aaa;
                   text-transform: uppercase; letter-spacing: 0.06em;
                   margin: 20px 0 10px; }
  .trade-row { display: flex; justify-content: space-between;
               align-items: center; padding: 8px 0;
               border-bottom: 1px solid #f0f0ec; font-size: 13px; }
  .trade-row:last-child { border-bottom: none; }
  .trade-symbol { font-weight: 500; }
  .progress-bar { background: #f0f0ec; border-radius: 4px;
                  height: 6px; margin: 8px 0 4px; overflow: hidden; }
  .progress-fill { height: 100%; border-radius: 4px; background: #1D9E75; }
  .footer { text-align: center; font-size: 11px; color: #ccc;
            padding: 8px 0; max-width: 560px; margin: 0 auto; }
  .alert-bar { border-radius: 8px; padding: 12px 16px;
               margin: 12px 0; font-size: 13px; }
  .alert-green { background: #EAF3DE; color: #3B6D11; border-left: 3px solid #639922; }
  .alert-amber { background: #FAEEDA; color: #854F0B; border-left: 3px solid #BA7517; }
  .alert-red   { background: #FCEBEB; color: #A32D2D; border-left: 3px solid #E24B4A; }
</style>
"""


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  RAPPORT QUOTIDIEN
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def send_daily_report(state, day_trades, balance, daily_pnl, macro_trend, profile_mode, opp_today):
    """
    Rapport quotidien court envoyé chaque soir.
    day_trades : liste de dicts {symbol, type, pnl_pct, usdt}
    daily_pnl  : float (variation USDT du jour)
    """
    today    = date.today().strftime("%A %d %B %Y").capitalize()
    month    = state.get("current_month", 1)
    cap_start= state.get("capital_start_of_month", 50.0)
    monthly_t= state.get("monthly_target", cap_start * 2)
    progress = min(int((balance / monthly_t) * 100), 100)
    pnl_class= "positive" if daily_pnl >= 0 else "negative"
    pnl_sign = "+" if daily_pnl >= 0 else ""

    trades_html = ""
    if day_trades:
        for t in day_trades:
            p = t.get("pnl_pct", 0) * 100
            cl = "positive" if p >= 0 else "negative"
            tag = " <span class='badge badge-blue'>OPP</span>" if t.get("type") == "opportunite" else ""
            trades_html += f"""
            <div class='trade-row'>
              <span class='trade-symbol'>{t['symbol']}{tag}</span>
              <span class='{cl}'>{'+' if p>=0 else ''}{p:.1f}% ({'+' if t['usdt']>=0 else ''}{t['usdt']:.2f} USDT)</span>
            </div>"""
    else:
        trades_html = "<div style='color:#aaa;font-size:13px;padding:8px 0;'>Aucun trade clôturé aujourd'hui.</div>"

    opp_html = ""
    if opp_today:
        opp_html = f"""
        <div class='alert-bar alert-amber'>
          Opportunité saisie : <strong>{opp_today['symbol']}</strong>
          — Score {opp_today['score']}/10
        </div>"""

    macro_badge = {"bullish": "badge-green", "bearish": "badge-red", "neutral": "badge-gray"}[macro_trend]
    macro_label = {"bullish": "BTC haussier", "bearish": "BTC baissier", "neutral": "BTC neutre"}[macro_trend]

    html = f"""<!DOCTYPE html><html><head><meta charset='utf-8'>{BASE_STYLE}</head><body>
    <div class='header'>
      <div class='bob-name'>Bob — Rapport quotidien</div>
      <div class='title'>Bilan du jour</div>
      <div class='date'>{today}</div>
    </div>

    <div class='card'>
      <div class='metric-row'>
        <div class='metric'>
          <div class='metric-label'>Capital actuel</div>
          <div class='metric-value'>{balance:.2f} €</div>
          <div class='metric-sub'>Mois {month}</div>
        </div>
        <div class='metric'>
          <div class='metric-label'>PnL du jour</div>
          <div class='metric-value {pnl_class}'>{pnl_sign}{daily_pnl:.2f} €</div>
          <div class='metric-sub'>{pnl_sign}{(daily_pnl/max(balance-daily_pnl,1)*100):.1f}%</div>
        </div>
        <div class='metric'>
          <div class='metric-label'>Objectif mois</div>
          <div class='metric-value'>{progress}%</div>
          <div class='metric-sub'>→ {monthly_t:.0f} €</div>
        </div>
      </div>

      <div class='progress-bar'>
        <div class='progress-fill' style='width:{progress}%;'></div>
      </div>
      <div style='font-size:11px;color:#aaa;text-align:right;'>{balance:.2f} € / {monthly_t:.0f} €</div>

      {opp_html}

      <div class='section-title'>Trades du jour</div>
      {trades_html}

      <div class='section-title'>Conditions de marché</div>
      <div style='font-size:13px;color:#555;'>
        <span class='badge {macro_badge}'>{macro_label}</span>
        &nbsp; Mode : {profile_mode}
      </div>
    </div>

    <div class='footer'>Bob — Trading bot autonome · Mois {month}/12</div>
    </body></html>"""

    subject = f"Bob · {pnl_sign}{daily_pnl:.2f}€ aujourd'hui · {balance:.2f}€ au total"
    send_email(subject, html)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  RAPPORT HEBDOMADAIRE
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def send_weekly_report(state, week_trades, balance, week_pnl, best_trade, worst_trade, opp_count, week_drawdown_days):
    """
    Rapport hebdomadaire détaillé envoyé chaque lundi.
    """
    today     = date.today().strftime("%d %B %Y")
    month     = state.get("current_month", 1)
    cap_start = state.get("capital_start_of_month", 50.0)
    monthly_t = state.get("monthly_target", cap_start * 2)
    progress  = min(int((balance / monthly_t) * 100), 100)
    history   = state.get("monthly_history", [])
    total_inj = state.get("total_injected", 0.0)
    opp_total = state.get("opportunities_taken", 0)
    pnl_class = "positive" if week_pnl >= 0 else "negative"
    pnl_sign  = "+" if week_pnl >= 0 else ""

    # Historique mensuel
    history_html = ""
    for m in history[-4:]:
        statut = "<span class='badge badge-green'>✓ Atteint</span>" if m.get("objectif_atteint") else "<span class='badge badge-red'>✗ Non atteint</span>"
        history_html += f"""
        <div class='trade-row'>
          <span>Mois {m['month']} — {m['palier']}</span>
          <span>{m['capital_end']:.2f} € {statut}</span>
        </div>"""

    if not history_html:
        history_html = "<div style='color:#aaa;font-size:13px;padding:8px 0;'>Premier mois en cours.</div>"

    # Meilleur / pire trade
    best_html  = f"<span class='positive'>+{best_trade['pnl_pct']*100:.1f}% sur {best_trade['symbol']}</span>" if best_trade else "<span class='neutral'>—</span>"
    worst_html = f"<span class='negative'>{worst_trade['pnl_pct']*100:.1f}% sur {worst_trade['symbol']}</span>" if worst_trade else "<span class='neutral'>—</span>"

    html = f"""<!DOCTYPE html><html><head><meta charset='utf-8'>{BASE_STYLE}</head><body>
    <div class='header'>
      <div class='bob-name'>Bob — Rapport hebdomadaire</div>
      <div class='title'>Bilan de la semaine</div>
      <div class='date'>Semaine du {today}</div>
    </div>

    <div class='card'>
      <div class='section-title'>Performance de la semaine</div>
      <div class='metric-row'>
        <div class='metric'>
          <div class='metric-label'>Capital</div>
          <div class='metric-value'>{balance:.2f} €</div>
          <div class='metric-sub'>Mois {month}</div>
        </div>
        <div class='metric'>
          <div class='metric-label'>PnL semaine</div>
          <div class='metric-value {pnl_class}'>{pnl_sign}{week_pnl:.2f} €</div>
          <div class='metric-sub'>{pnl_sign}{(week_pnl/max(balance-week_pnl,1)*100):.1f}%</div>
        </div>
        <div class='metric'>
          <div class='metric-label'>Objectif mois</div>
          <div class='metric-value'>{progress}%</div>
          <div class='metric-sub'>→ {monthly_t:.0f} €</div>
        </div>
      </div>

      <div class='progress-bar'>
        <div class='progress-fill' style='width:{progress}%;'></div>
      </div>
      <div style='font-size:11px;color:#aaa;text-align:right;margin-bottom:16px;'>
        {balance:.2f} € / {monthly_t:.0f} €
      </div>

      <div class='section-title'>Faits marquants</div>
      <div class='trade-row'>
        <span>Meilleur trade</span><span>{best_html}</span>
      </div>
      <div class='trade-row'>
        <span>Pire trade</span><span>{worst_html}</span>
      </div>
      <div class='trade-row'>
        <span>Opportunités saisies cette semaine</span>
        <span><strong>{opp_count}</strong> ({opp_total} au total)</span>
      </div>
      <div class='trade-row'>
        <span>Jours drawdown déclenchés</span>
        <span>{'<span class="badge badge-red">' + str(week_drawdown_days) + ' jour(s)</span>' if week_drawdown_days > 0 else '<span class="badge badge-green">Aucun</span>'}</span>
      </div>
      <div class='trade-row'>
        <span>Capital injecté (total externe)</span>
        <span class='positive'>+{total_inj:.2f} €</span>
      </div>
    </div>

    <div class='card'>
      <div class='section-title'>Historique mensuel</div>
      {history_html}
    </div>

    <div class='card'>
      <div class='section-title'>Analyse</div>
      <div style='font-size:13px;color:#555;line-height:1.7;'>
        {'Bob est sur la bonne trajectoire — objectif mensuel en vue.' if progress >= 60 else
         'Bob est en retard sur l\'objectif mensuel. Il a ajusté son profil de risque.' if progress >= 30 else
         'Semaine difficile. Bob a activé son mode défensif et attend de meilleures conditions.'}
        {'<br>Aucun drawdown cette semaine — capital bien protégé.' if week_drawdown_days == 0 else
         f'<br>{week_drawdown_days} jour(s) de drawdown déclenché — trading suspendu pour protéger le capital.'}
        {f'<br>{opp_count} opportunité(s) saisie(s) cette semaine en dehors du trading habituel.' if opp_count > 0 else ''}
      </div>
    </div>

    <div class='footer'>Bob — Trading bot autonome · 50€ → 500€ en 12 mois</div>
    </body></html>"""

    subject = f"Bob · Bilan semaine · {balance:.2f}€ · Objectif mois {progress}%"
    send_email(subject, html)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  ALERTES IMMÉDIATES
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def alert_opportunity(opp, balance, mode):
    tier_label = "EXCEPTIONNELLE" if mode == "exceptionnel" else "FORTE"
    color      = "#E24B4A" if mode == "exceptionnel" else "#BA7517"
    bg         = "#FCEBEB" if mode == "exceptionnel" else "#FAEEDA"
    reasons    = "".join(f"<li>{r}</li>" for r in opp.get("reasons", []))
    action     = "<br><strong>Bob attend ta validation 15 min.</strong> Réponds avec <code>python bob.py --saisir</code> ou <code>--ignorer</code>." if mode == "exceptionnel" else "<br>Bob a saisi cette position automatiquement."

    html = f"""<!DOCTYPE html><html><head><meta charset='utf-8'>{BASE_STYLE}</head><body>
    <div class='header'>
      <div class='bob-name'>Bob — Alerte</div>
      <div class='title'>Opportunité {tier_label}</div>
      <div class='date'>{datetime.now().strftime('%d/%m/%Y %H:%M')}</div>
    </div>
    <div class='card'>
      <div style='background:{bg};border-radius:8px;padding:16px;margin-bottom:16px;border-left:3px solid {color};'>
        <div style='font-size:18px;font-weight:500;color:{color};'>{opp['symbol']}</div>
        <div style='font-size:28px;font-weight:500;margin:4px 0;'>Score {opp['score']}/10</div>
        <div style='font-size:13px;color:#666;'>Prix : {opp['price']:.4f} USDT</div>
      </div>
      <div class='section-title'>Signaux détectés</div>
      <ul style='font-size:13px;color:#555;line-height:1.8;padding-left:20px;'>{reasons}</ul>
      <div class='section-title'>Capital engagé</div>
      <div style='font-size:16px;font-weight:500;'>{balance * 0.40:.2f} € (40% du capital)</div>
      <div style='font-size:13px;color:#aaa;margin-top:8px;'>{action}</div>
    </div>
    <div class='footer'>Bob — Alerte automatique</div>
    </body></html>"""

    subject = f"Bob · Opportunité {tier_label} · {opp['symbol']} · Score {opp['score']}/10"
    send_email(subject, html)


def alert_objective_reached(balance, day, month, tier_label, prime_pct):
    html = f"""<!DOCTYPE html><html><head><meta charset='utf-8'>{BASE_STYLE}</head><body>
    <div class='header'>
      <div class='bob-name'>Bob — Objectif atteint</div>
      <div class='title'>Mois {month} terminé !</div>
      <div class='date'>{date.today().strftime('%d %B %Y')}</div>
    </div>
    <div class='card'>
      <div class='alert-bar alert-green'>
        Bob a atteint son objectif mensuel au jour {day}/31.
      </div>
      <div class='metric-row'>
        <div class='metric'>
          <div class='metric-label'>Capital atteint</div>
          <div class='metric-value positive'>{balance:.2f} €</div>
        </div>
        <div class='metric'>
          <div class='metric-label'>Prime débloquée</div>
          <div class='metric-value'>{int(prime_pct*100)}%</div>
          <div class='metric-sub'>{tier_label}</div>
        </div>
      </div>
      <div style='font-size:13px;color:#555;margin-top:12px;'>
        Bob attend ta validation pour continuer.<br>
        Lance : <code>python bob.py --valider</code>
      </div>
    </div>
    <div class='footer'>Bob — Trading bot autonome</div>
    </body></html>"""

    subject = f"Bob · Objectif Mois {month} atteint · {balance:.2f}€ · Jour {day}"
    send_email(subject, html)


def alert_drawdown(balance, loss_pct, day):
    html = f"""<!DOCTYPE html><html><head><meta charset='utf-8'>{BASE_STYLE}</head><body>
    <div class='header'>
      <div class='bob-name'>Bob — Alerte sécurité</div>
      <div class='title'>Drawdown déclenché</div>
      <div class='date'>{datetime.now().strftime('%d/%m/%Y %H:%M')}</div>
    </div>
    <div class='card'>
      <div class='alert-bar alert-red'>
        Bob a perdu {loss_pct:.1f}% aujourd'hui — trading suspendu jusqu'à demain.
      </div>
      <div class='metric-row'>
        <div class='metric'>
          <div class='metric-label'>Capital actuel</div>
          <div class='metric-value negative'>{balance:.2f} €</div>
        </div>
        <div class='metric'>
          <div class='metric-label'>Perte du jour</div>
          <div class='metric-value negative'>-{loss_pct:.1f}%</div>
        </div>
      </div>
      <div style='font-size:13px;color:#555;margin-top:12px;'>
        Toutes les positions ont été fermées. Bob reprendra demain matin.
      </div>
    </div>
    <div class='footer'>Bob — Alerte automatique</div>
    </body></html>"""

    subject = f"Bob · Drawdown -{loss_pct:.1f}% · Trading suspendu aujourd'hui"
    send_email(subject, html)
