"""Master Brain: combina los reportes de los 7 bots, aplica vetos y alerta por Telegram."""
import logging
import time

from . import telegram
from .config import BOT_NAMES
from .store import Store

log = logging.getLogger("master")

BOTS = BOT_NAMES
# Suman 1.0. "vob" y "utbot" son bots de eventos (puntúan alto solo con señal reciente).
WEIGHTS = {"wyckoff": 0.18, "volume": 0.15, "momentum": 0.14, "volatility": 0.12,
           "intelligence": 0.11, "vob": 0.17, "utbot": 0.13}
SHORT_NAME = {"wyckoff": "wyck", "volume": "vol", "momentum": "mom", "volatility": "vola",
              "intelligence": "intel", "vob": "vob", "utbot": "ut"}
MIN_REPORTS = max(4, len(BOTS) - 2)  # mínimo de especialistas con dato fresco para evaluar un símbolo


def evaluate(symbol, reps, cfg):
    """reps: {bot: reporte}. Devuelve dict con decisión LONG / SHORT / WAIT."""
    present = {b: r for b, r in reps.items() if r}
    if len(present) < MIN_REPORTS:
        return {"symbol": symbol, "decision": "WAIT", "reason": f"solo {len(present)} reportes", "long": 0, "short": 0}

    wsum = sum(WEIGHTS[b] for b in present)
    scores = {d: sum(WEIGHTS[b] * present[b][d] for b in present) / wsum for d in ("long", "short")}
    votes = {d: sum(1 for b in present if present[b][d] >= cfg.vote_min) for d in ("long", "short")}
    diag = {b: present[b].get("diag", {}) for b in present}
    any_rep = next(iter(present.values()))
    price, qv = any_rep.get("price"), any_rep.get("qv", 0)

    vetoes = {"long": [], "short": []}
    if qv < cfg.min_quote_volume:
        for d in vetoes:
            vetoes[d].append("liquidez insuficiente")
    vol = diag.get("volatility", {})
    mom = diag.get("momentum", {})
    intel = diag.get("intelligence", {})
    ut = diag.get("utbot", {})
    if vol.get("parabolic"):
        vetoes["long"].append("ya parabólico (no perseguir)")
    if intel.get("funding_extreme_long"):
        vetoes["long"].append("funding extremo (longs saturados)")
    if "volatility" in present and not vol.get("prior_extension"):
        vetoes["short"].append("sin extensión previa")
    if "volatility" in present and not vol.get("rolling_over"):
        vetoes["short"].append("sin giro confirmado")
    if mom.get("accelerating_up"):
        vetoes["short"].append("momentum aún acelerando")

    thr = {"long": cfg.long_threshold, "short": cfg.short_threshold}
    cands = []
    for d in ("long", "short"):
        if scores[d] >= thr[d] and votes[d] >= cfg.min_agreement and not vetoes[d]:
            cands.append(d)
    decision = "WAIT"
    if cands:
        decision = max(cands, key=lambda d: scores[d]).upper()

    notes = [n for b in present for n in present[b].get("notes", [])]
    return {
        "symbol": symbol, "decision": decision, "price": price, "qv": qv,
        "long": round(scores["long"], 1), "short": round(scores["short"], 1),
        "votes": votes, "n_bots": len(present), "vetoes": vetoes, "notes": notes,
        "ut_stop": ut.get("stop"),
        "by_bot": {b: {"long": present[b]["long"], "short": present[b]["short"]} for b in present},
    }


def format_alert(dec, cfg):
    d = dec["decision"].lower()
    icon = "🟢 LONG" if d == "long" else "🔴 SHORT"
    lines = [
        f"{icon}  {dec['symbol']}",
        f"Score: {dec[d]:.1f}  |  Votos: {dec['votes'][d]}/{dec['n_bots']}",
        f"Precio: {dec['price']}  |  Vol 24h: ${dec['qv'] / 1e6:.1f}M",
        " | ".join(f"{SHORT_NAME.get(b, b[:4])} {v[d]:.0f}" for b, v in dec["by_bot"].items()),
    ]
    # Referencia de stop: trailing stop del UT Bot, solo si está del lado correcto del precio
    stop, price = dec.get("ut_stop"), dec.get("price")
    if stop and price and ((d == "long" and stop < price) or (d == "short" and stop > price)):
        lines.append(f"Ref. stop (UT): {stop:.8g}  ({(stop / price - 1) * 100:+.2f}%)")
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
    decisions = [evaluate(s, r, cfg) for s, r in by_symbol.items()]
    sent = 0
    for dec in decisions:
        if dec["decision"] in ("LONG", "SHORT"):
            if store.try_cooldown(dec["symbol"], dec["decision"], cfg.cooldown_min):
                telegram.send(cfg.tg_token, cfg.tg_chat, format_alert(dec, cfg))
                log.info("ALERTA %s %s score=%.1f", dec["decision"], dec["symbol"], dec[dec["decision"].lower()])
                sent += 1
    top = sorted(decisions, key=lambda x: -max(x["long"], x["short"]))[:3]
    log.info("ciclo: %d símbolos, %d alertas. Top: %s", len(decisions), sent,
             "; ".join(f"{t['symbol']} L{t['long']}/S{t['short']}" for t in top) or "-")
    return decisions


def run_master(cfg):
    store = Store(cfg.redis_url)
    log.info("master started (long>=%s short>=%s votos>=%s cooldown=%smin dry_run=%s)",
             cfg.long_threshold, cfg.short_threshold, cfg.min_agreement, cfg.cooldown_min, cfg.dry_run)
    if cfg.startup_message:
        telegram.send(cfg.tg_token, cfg.tg_chat, f"✅ Crypto Pump Hunter: Master iniciado ({len(BOTS)} especialistas). Modo solo-señal.")
    while True:
        try:
            dead = [b for b in BOTS if not store.alive(b)]
            if dead:
                log.warning("bots sin heartbeat: %s", ", ".join(dead))
            run_once(store, cfg)
        except Exception as e:
            log.error("fallo de ciclo master: %s: %s", type(e).__name__, e)
        time.sleep(cfg.master_interval)
