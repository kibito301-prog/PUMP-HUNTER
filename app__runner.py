"""Bucle de un bot especialista: escanea el universo y publica un reporte por símbolo en Redis."""
import logging
import time

from .exchange import fetch_df, get_universe, make_exchange
from .store import Store

log = logging.getLogger("runner")


def run_cycle(ex, cfg, store, mod, reload_markets=False):
    ttl = max(300, cfg.scan_interval * 4)
    universe = get_universe(ex, cfg, reload_markets)
    ctx = mod.prepare(ex, cfg)
    ok = fail = 0
    for sym, qv, price in universe:
        try:
            df = fetch_df(ex, sym, cfg.timeframe, cfg.candle_limit, ttl=cfg.cache_ttl)
            res = mod.analyze(df, ctx, sym)
            if res is None:
                continue
            res.update({"bot": mod.NAME, "symbol": sym, "ts": time.time(),
                        "price": float(df.close.iloc[-1]), "qv": qv,
                        "bar_ts": float(df.ts.iloc[-1]), "bar_high": float(df.high.iloc[-1]),
                        "bar_low": float(df.low.iloc[-1]), "bar_close": float(df.close.iloc[-1])})
            store.put_report(mod.NAME, sym, res, ttl)
            ok += 1
        except Exception as e:
            fail += 1
            log.warning("%s: error en %s: %s", mod.NAME, sym, type(e).__name__)
    store.heartbeat(mod.NAME, {"symbols": ok, "errors": fail}, ttl=ttl)
    log.info("%s ciclo OK: %d símbolos, %d errores (universo %d)", mod.NAME, ok, fail, len(universe))


def run_bot(cfg, mod):
    ex = make_exchange(cfg)
    store = Store(cfg.redis_url)
    log.info("%s started (exchange=%s, tf=%s, top=%d, cada %ds)",
             mod.NAME, cfg.exchange_id, cfg.timeframe, cfg.top_symbols, cfg.scan_interval)
    n = 0
    while True:
        t0 = time.time()
        try:
            run_cycle(ex, cfg, store, mod, reload_markets=(n % 40 == 0))
        except Exception as e:
            log.error("%s: fallo de ciclo: %s: %s", mod.NAME, type(e).__name__, e)
        n += 1
        time.sleep(max(5, cfg.scan_interval - (time.time() - t0)))
