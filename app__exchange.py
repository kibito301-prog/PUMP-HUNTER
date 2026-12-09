import threading
import time

import ccxt
import pandas as pd


def make_exchange(cfg):
    cls = getattr(ccxt, cfg.exchange_id)
    opts = {"enableRateLimit": True, "timeout": 20000}
    if cfg.service == "all":
        opts["rateLimit"] = 500  # 5 hilos comparten IP: ~10 peticiones/s en total
    if cfg.exchange_id == "bingx":
        opts["options"] = {"defaultType": "swap", "defaultSubType": "linear"}
    return cls(opts)


def is_crypto_base(base):
    """BingX lista también divisas/materias primas/acciones (p. ej. NCFXEUR2USD, NCCO1OILWTI2USD, NCSKAAPL2USD)."""
    b = (base or "").upper()
    return not (b.startswith("NC") and b.endswith("USD"))


def get_universe(ex, cfg, reload_markets=False):
    """Perpetuos lineales USDT activos, ordenados por volumen 24h (quote)."""
    markets = ex.load_markets(reload_markets)
    syms = [
        s for s, m in markets.items()
        if m.get("swap") and m.get("linear") and m.get("active") is not False
        and m.get("settle") == cfg.quote and m.get("quote") == cfg.quote
        and (not cfg.only_crypto or is_crypto_base(m.get("base")))
    ]
    try:
        tickers = ex.fetch_tickers(syms)
    except Exception:
        tickers = ex.fetch_tickers()
    rows = []
    for s in syms:
        t = tickers.get(s)
        if not t:
            continue
        last = t.get("last") or t.get("close")
        qv = t.get("quoteVolume")
        if not qv and t.get("baseVolume") and last:
            qv = t["baseVolume"] * last
        if not qv or not last or qv < cfg.min_quote_volume:
            continue
        rows.append((s, float(qv), float(last)))
    rows.sort(key=lambda r: -r[1])
    return rows[: cfg.top_symbols]


_cache = {}
_locks = {}
_guard = threading.Lock()


def _key_lock(key):
    with _guard:
        return _locks.setdefault(key, threading.Lock())


def fetch_df(ex, symbol, timeframe, limit, ttl=0):
    """Velas CERRADAS (se descarta la última, que aún se forma). Con ttl>0 las velas se comparten entre bots
    del mismo proceso (modo SERVICE=all): una sola petición al exchange por símbolo en vez de siete."""
    key = (symbol, timeframe, limit)
    with _key_lock(key):
        hit = _cache.get(key)
        if ttl > 0 and hit and time.time() - hit[0] < ttl:
            return hit[1]
        raw = ex.fetch_ohlcv(symbol, timeframe, limit=limit)
        df = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"]).astype(float)
        df = df.sort_values("ts").drop_duplicates("ts").reset_index(drop=True)
        df = df.iloc[:-1].reset_index(drop=True)
        _cache[key] = (time.time(), df)
        return df
