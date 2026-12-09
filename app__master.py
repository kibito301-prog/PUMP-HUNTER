"""Master Brain: combina los 7 especialistas, aplica vetos, ajusta el umbral según contexto, calcula el plan
(entrada, stop ATR, objetivos) y alerta por Telegram. Seguimiento en papel de cada señal."""
import logging
import time
from datetime import datetime, timezone

from . import telegram, tracker
from .store import Store

log = logging.getLogger("master")

BOTS = ["wyckoff", "orderflow", "momentum", "volume", "squeeze", "volatility", "intelligence"]
WEIGHTS = {"orderflow": 0.18, "wyckoff": 0.17, "momentum": 0.16, "volume": 0.13,
           "squeeze": 0.12, "volatility": 0.12, "intelligence": 0.12}
LABEL = {"wyckoff": "Wyc", "orderflow": "Flw", "momentum": "Mom", "volume": "Vol",
         "squeeze": "Sqz", "volatility": "Vlt", "intelligence": "Int"}
PREMIUM_HOURS = [(0, 2), (7, 9), (13, 16)]   # UTC: sesiones con más liquidez (de Altcoin Explosion v6)
MIN_REPORTS = 5  # mínimo de especialistas con dato fresco para evaluar un símbolo


def _score(present, d):
    items = [(b, present[b][d]) for b in present if present[b].get(d) is not None]
    if not items:
        return 0.0
    w = sum(WEIGHTS[b] for b, _ in items)
    return sum(WEIGHTS[b] * s for b, s in items) / w


def _votes(present, d, vote_min):
    return sum(1 for b in present if present[b].get(d) is not None and present[b][d] >= vote_min)


def make_plan(d, price, vol, cfg):
    """Plan de operación basado en ATR + swing (nearest stop, como Altcoin Explosion v6). Devuelve (plan, motivo_veto)."""
    atr = vol.get("atr")
    if not atr or atr <= 0 or not price:
        return None, "sin ATR"
    if d == "long":
        stop = max(vol.get("swing_low", price - cfg.stop_atr * atr) - 0.1 * atr, price - cfg.stop_atr * atr)
        risk = price - stop
    else:
        stop = min(vol.get("swing_high", price + cfg.stop_atr * atr) + 0.1 * atr, price + cfg.stop_atr * atr)
        risk = stop - price
    if risk < cfg.min_risk_atr * atr or risk > cfg.max_risk_atr * atr:
        return None, f"riesgo fuera de rango ({risk / atr:.2f} ATR)"
    s = 1 if d == "long" else -1
    return {"entry": price, "stop": stop, "risk": risk, "atr": atr,
            "tp1": price + s * risk * cfg.tp1_r, "tp2": price + s * risk * cfg.tp2_r,
            "risk_atr": risk / atr}, None


def evaluate(symbol, reps, cfg):
    """reps: {bot: reporte}. Devuelve dict con decisión LONG / SHORT / WAIT."""
    present = {b: r for b, r in reps.items() if r and b in WEIGHTS}
    if len(present) < MIN_REPORTS:
        return {"symbol": symbol, "decision": "WAIT", "reason": f"solo {len(present)} reportes", "long": 0, "short": 0}

    scores = {d: _score(present, d) for d in ("long", "short")}
    votes = {d: _votes(present, d, cfg.vote_min) for d in ("long", "short")}
    diag = {b: present[b].get("diag", {}) for b in present}
    any_rep = max(present.values(), key=lambda x: x.get("bar_ts", 0))
    price, qv, bar_ts = any_rep.get("price"), any_rep.get("qv", 0), any_rep.get("bar_ts", 0)
    vol, mom, intel, sqz = (diag.get(k, {}) for k in ("volatility", "momentum", "intelligence", "squeeze"))

    # --- umbral adaptativo (baja volatilidad +, hora premium -, squeeze muy silencioso -)
    hour = datetime.fromtimestamp(bar_ts / 1000, timezone.utc).hour if bar_ts else -1
    premium = any(a <= hour < b for a, b in PREMIUM_HOURS)
    adj = cfg.adapt_points * (int(bool(vol.get("low_vol"))) - int(premium) - int(bool(sqz.get("quiet_strong"))))
    adj = max(-cfg.adapt_points, min(cfg.adapt_points, adj))
    thr = {"long": cfg.long_threshold + adj, "short": cfg.short_threshold + adj}

    vetoes = {"long": [], "short": []}
    if qv < cfg.min_quote_volume:
        for d in vetoes:
            vetoes[d].append("liquidez insuficiente")
    if vol.get("atr_pct") is not None and vol["atr_pct"] < cfg.min_atr_pct:
        for d in vetoes:
            vetoes[d].append(f"ATR bajo ({vol['atr_pct']:.2f}%)")
    if vol.get("parabolic"):
        vetoes["long"].append("ya parabólico (no perseguir)")
    if intel.get("funding_extreme_long"):
        vetoes["long"].append("funding extremo (longs saturados)")
    if vol and not vol.get("prior_extension"):
        vetoes["short"].append("sin extensión previa")
    if vol and not vol.get("rolling_over"):
        vetoes["short"].append("sin giro confirmado")
    if mom.get("accelerating_up"):
        vetoes["short"].append("momentum aún acelerando")

    plans = {}
    for d in ("long", "short"):
        plans[d], why = make_plan(d, price, vol, cfg)
        if why:
            vetoes[d].append(why)

    cands = [d for d in ("long", "short")
             if scores[d] >= thr[d] and votes[d] >= cfg.min_agreement and not vetoes[d]]
    decision = max(cands, key=lambda d: scores[d]).upper() if cands else "WAIT"

    notes = [n for b in present for n in present[b].get("notes", [])]
    return {
        "symbol": symbol, "decision": decision, "price": price, "qv": qv, "bar_ts": bar_ts,
        "long": round(scores["long"], 1), "short": round(scores["short"], 1), "thr": thr, "adj": adj,
        "votes": votes, "n_bots": len(present), "vetoes": vetoes, "notes": notes, "diag": diag,
        "plan": plans.get(decision.lower()) if decision != "WAIT" else None,
        "by_bot": {b: {"long": present[b].get("long"), "short": present[b].get("short")} for b in present},
    }


def _f(x):
    return "-" if x is None else f"{x:.0f}"


def format_alert(dec, cfg):
    d = dec["decision"].lower()
    p = dec["plan"]
    icon = "🟢 LONG" if d == "long" else "🔴 SHORT"
    of, vol, intel = dec["diag"].get("orderflow", {}), dec["diag"].get("volatility", {}), dec["diag"].get("intelligence", {})
    lines = [
        f"{icon}  {dec['symbol']}",
        f"Score {dec[d]:.1f} (umbral {dec['thr'][d]:.0f})  |  Votos {dec['votes'][d]}/{dec['n_bots']}",
        f"Entrada {p['entry']:.6g}  |  Stop {p['stop']:.6g} ({p['risk_atr']:.1f} ATR)",
        f"TP1 {p['tp1']:.6g} ({cfg.tp1_r}R, cierra {cfg.tp1_pct * 100:.0f}%)  |  TP2 {p['tp2']:.6g} ({cfg.tp2_r}R)",
        f"BE a {cfg.be_r}R, trailing {cfg.trail_atr} ATR tras TP1, salida a las {cfg.max_hold_bars} velas",
        f"ATR {vol.get('atr_pct', 0):.2f}% (pend. {vol.get('atr_slope', 0):+.2f})  |  CVD pend. {of.get('cvd_slope', 0):+.2f}"
        + (f"  |  FR vs BTC {intel['rel_strength']:+.1f}%" if intel.get("rel_strength") is not None else ""),
        "Bots: " + " ".join(f"{LABEL[b]} {_f(v[d])}" for b, v in dec["by_bot"].items()),
        f"Vol 24h ${dec['qv'] / 1e6:.1f}M",
    ]
    if dec["notes"]:
        lines.append("Notas: " + ", ".join(dict.fromkeys(dec["notes"])))
    lines.append("⚠️ Solo señal informativa. No se ejecutan órdenes. No es consejo financiero.")
    return "\n".join(lines)


def collect(store, max_age):
    now = time.time()
    by_symbol = {}
    for bot in BOTS:
        for sym, rep in store.get_reports(bot).items():
            if now - rep.get("ts", 0) <= max_age:
                by_symbol.setdefault(sym, {})[bot] = rep
    return by_symbol


def run_once(store, cfg):
    max_age = max(300, cfg.scan_interval * 3)
    by_symbol = collect(store, max_age)
    if cfg.track_signals:
        for msg in tracker.update_signals(store, cfg, by_symbol):
            telegram.send(cfg.tg_token, cfg.tg_chat, msg)
            log.info("RESULTADO %s", msg.replace("\n", " | "))
    decisions = [evaluate(s, r, cfg) for s, r in by_symbol.items()]
    sent = 0
    ok, why = tracker.circuit_status(store, cfg)
    cands = sorted((d for d in decisions if d["decision"] in ("LONG", "SHORT")),
                   key=lambda d: -d[d["decision"].lower()])
    if cands and not ok:
        log.warning("%d candidatas bloqueadas por disyuntor: %s", len(cands), why)
    for dec in cands if ok else []:
        ok, why = tracker.circuit_status(store, cfg)
        if not ok:
            log.warning("disyuntor activo: %s", why)
            break
        if store.try_cooldown(dec["symbol"], dec["decision"], cfg.cooldown_min):
            telegram.send(cfg.tg_token, cfg.tg_chat, format_alert(dec, cfg))
            tracker.count_alert(store)
            if cfg.track_signals:
                tracker.open_signal(store, dec, cfg)
            log.info("ALERTA %s %s score=%.1f", dec["decision"], dec["symbol"], dec[dec["decision"].lower()])
            sent += 1
    top = sorted(decisions, key=lambda x: -max(x["long"], x["short"]))[:3]
    log.info("ciclo: %d símbolos, %d alertas. Top: %s", len(decisions), sent,
             "; ".join(f"{t['symbol']} L{t['long']}/S{t['short']}" for t in top) or "-")
    return decisions


def run_master(cfg):
    store = Store(cfg.redis_url)
    log.info("master started (long>=%s short>=%s votos>=%s cooldown=%smin ATR>=%s%% dry_run=%s)",
             cfg.long_threshold, cfg.short_threshold, cfg.min_agreement, cfg.cooldown_min, cfg.min_atr_pct, cfg.dry_run)
    if cfg.startup_message:
        telegram.send(cfg.tg_token, cfg.tg_chat, "✅ Crypto Pump Hunter v2: Master iniciado. Modo solo-señal.")
    while True:
        try:
            dead = [b for b in BOTS if not store.alive(b)]
            if dead:
                log.warning("bots sin heartbeat: %s", ", ".join(dead))
            run_once(store, cfg)
        except Exception as e:
            log.error("fallo de ciclo master: %s: %s", type(e).__name__, e)
        time.sleep(cfg.master_interval)
