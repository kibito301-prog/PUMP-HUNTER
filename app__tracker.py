"""Seguimiento en papel (paper trading) de cada señal enviada. NO opera: calcula qué habría pasado con el plan
(stop, TP1 parcial, break-even, trailing, TP2, tiempo máximo) y acumula estadísticas en R."""
import json
import time
from datetime import datetime, timezone

from .config import tf_seconds

OPEN_KEY = "signals:open"
STATS_KEY = "stats"


def _day():
    return datetime.now(timezone.utc).strftime("%Y%m%d")


def open_signal(store, dec, cfg):
    plan = dec["plan"]
    sig = {
        "id": f"{dec['symbol']}|{dec['decision']}|{int(time.time())}",
        "symbol": dec["symbol"], "dir": dec["decision"], "entry": plan["entry"], "stop": plan["stop"],
        "risk": plan["risk"], "atr": plan["atr"], "bar_ts": dec["bar_ts"], "bars": 0,
        "stop_r": -1.0, "tp1_done": False, "hi_r": 0.0, "opened": time.time(),
    }
    store.r.hset(OPEN_KEY, sig["id"], json.dumps(sig))
    return sig


def step(sig, bar, cfg):
    """Procesa UNA vela cerrada (high/low/close). Devuelve (cerrada, R_total, motivo). Conservador: si en la misma
    vela caben stop y objetivo, asume que saltó primero el stop."""
    s = 1.0 if sig["dir"] == "LONG" else -1.0
    risk = sig["risk"]
    fav = bar["high"] if s > 0 else bar["low"]
    adv = bar["low"] if s > 0 else bar["high"]
    fav_r = s * (fav - sig["entry"]) / risk
    adv_r = s * (adv - sig["entry"]) / risk
    close_r = s * (bar["close"] - sig["entry"]) / risk
    sig["bars"] += 1
    done = sig["tp1_done"]
    banked = cfg.tp1_pct * cfg.tp1_r if done else 0.0
    rest = (1 - cfg.tp1_pct) if done else 1.0

    if adv_r <= sig["stop_r"]:
        reason = "STOP" if sig["stop_r"] < 0 else ("BE/TRAIL" if done else "BE")
        return True, banked + rest * sig["stop_r"], reason
    if done and fav_r >= cfg.tp2_r:
        return True, banked + rest * cfg.tp2_r, "TP2"
    if not done and fav_r >= cfg.tp1_r:
        sig["tp1_done"] = True
        sig["stop_r"] = max(sig["stop_r"], 0.0)
    if fav_r >= cfg.be_r:
        sig["stop_r"] = max(sig["stop_r"], 0.0)
    sig["hi_r"] = max(sig["hi_r"], fav_r)
    if sig["tp1_done"]:
        atr_r = sig["atr"] / risk
        sig["stop_r"] = max(sig["stop_r"], 0.0, sig["hi_r"] - cfg.trail_atr * atr_r)
    if sig["bars"] >= cfg.max_hold_bars:
        banked = cfg.tp1_pct * cfg.tp1_r if sig["tp1_done"] else 0.0
        rest = (1 - cfg.tp1_pct) if sig["tp1_done"] else 1.0
        return True, banked + rest * close_r, "TIEMPO"
    return False, 0.0, ""


def record(store, cfg, sig, total_r, reason):
    """Actualiza estadísticas, racha y pausas. Devuelve el texto del resultado para Telegram."""
    r = store.r
    day = _day()
    r.hincrby(STATS_KEY, "n", 1)
    r.hincrbyfloat(STATS_KEY, "sumR", total_r)
    if total_r > 0:
        r.hincrby(STATS_KEY, "wins", 1)
        r.hset(STATS_KEY, "streak", 0)
    elif total_r < -0.25:
        streak = r.hincrby(STATS_KEY, "streak", 1)
        if cfg.max_streak > 0 and streak >= cfg.max_streak:
            r.set("pause_until", time.time() + cfg.pause_bars * tf_seconds(cfg.timeframe))
            r.hset(STATS_KEY, "streak", 0)
    r.incrbyfloat(f"dayR:{day}", total_r)
    r.expire(f"dayR:{day}", 3 * 86400)
    st = stats(store)
    icon = "✅" if total_r > 0 else ("➖" if total_r > -0.25 else "❌")
    return (f"{icon} Resultado (papel) {sig['symbol']} {sig['dir']}: {total_r:+.2f}R ({reason})\n"
            f"Acumulado: {st['n']} señales | acierto {st['win_pct']:.0f}% | expectativa {st['exp_r']:+.2f}R | total {st['sum_r']:+.1f}R")


def stats(store):
    h = store.r.hgetall(STATS_KEY)
    n = int(float(h.get("n", 0)))
    wins = int(float(h.get("wins", 0)))
    sum_r = float(h.get("sumR", 0))
    return {"n": n, "wins": wins, "sum_r": sum_r, "win_pct": (wins / n * 100) if n else 0.0,
            "exp_r": (sum_r / n) if n else 0.0}


def update_signals(store, cfg, by_symbol):
    """Avanza todas las señales abiertas con las velas cerradas nuevas. Devuelve lista de textos de resultado."""
    out = []
    for sid, raw in store.r.hgetall(OPEN_KEY).items():
        sig = json.loads(raw)
        reps = by_symbol.get(sig["symbol"])
        if not reps:
            continue
        rep = max(reps.values(), key=lambda x: x.get("bar_ts", 0))
        if rep.get("bar_ts", 0) <= sig["bar_ts"]:
            continue
        bar = {"high": rep["bar_high"], "low": rep["bar_low"], "close": rep["bar_close"]}
        sig["bar_ts"] = rep["bar_ts"]
        closed, total_r, reason = step(sig, bar, cfg)
        if closed:
            out.append(record(store, cfg, sig, total_r, reason))
            store.r.hdel(OPEN_KEY, sid)
        else:
            store.r.hset(OPEN_KEY, sid, json.dumps(sig))
    return out


def circuit_status(store, cfg):
    """(ok, motivo): pausa por racha, pérdida diaria máxima o tope de alertas del día."""
    r = store.r
    pu = r.get("pause_until")
    if pu and float(pu) > time.time():
        mins = (float(pu) - time.time()) / 60
        return False, f"pausa por racha de pérdidas ({mins:.0f} min)"
    if cfg.max_day_loss_r > 0 and float(r.get(f"dayR:{_day()}") or 0) <= -cfg.max_day_loss_r:
        return False, f"pérdida diaria máxima ({cfg.max_day_loss_r}R)"
    if cfg.max_alerts_day > 0 and int(r.get(f"alerts:{_day()}") or 0) >= cfg.max_alerts_day:
        return False, f"tope de {cfg.max_alerts_day} alertas hoy"
    return True, ""


def count_alert(store):
    k = f"alerts:{_day()}"
    store.r.incr(k)
    store.r.expire(k, 3 * 86400)
