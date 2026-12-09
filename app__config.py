import os
from dataclasses import dataclass


def _f(name, default):
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return float(default)


def _i(name, default):
    return int(_f(name, default))


def _b(name, default):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Config:
    service: str
    redis_url: str
    exchange_id: str
    quote: str
    scan_interval: int
    top_symbols: int
    timeframe: str
    candle_limit: int
    min_quote_volume: float
    tg_token: str
    tg_chat: str
    long_threshold: float
    short_threshold: float
    min_agreement: int
    cooldown_min: int
    dry_run: bool
    master_interval: int
    vote_min: float
    startup_message: bool
    min_atr_pct: float
    stop_atr: float
    min_risk_atr: float
    max_risk_atr: float
    tp1_r: float
    tp1_pct: float
    tp2_r: float
    be_r: float
    trail_atr: float
    adapt_points: float
    only_crypto: bool
    cache_ttl: int
    track_signals: bool
    max_hold_bars: int
    max_alerts_day: int
    max_day_loss_r: float
    max_streak: int
    pause_bars: int


def load() -> Config:
    return Config(
        service=os.getenv("SERVICE", "").strip().lower(),
        redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        exchange_id=os.getenv("EXCHANGE_ID", "bingx").strip().lower(),
        quote=os.getenv("QUOTE", "USDT").strip().upper(),
        scan_interval=_i("SCAN_INTERVAL_SEC", 90),
        top_symbols=_i("TOP_SYMBOLS", 35),
        timeframe=os.getenv("TIMEFRAME", "5m"),
        candle_limit=max(_i("CANDLE_LIMIT", 120), 100),
        min_quote_volume=_f("MIN_QUOTE_VOLUME", 3_000_000),
        tg_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        tg_chat=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        long_threshold=_f("LONG_THRESHOLD", 70),
        short_threshold=_f("SHORT_THRESHOLD", 65),
        min_agreement=_i("MIN_BOT_AGREEMENT", 3),
        cooldown_min=_i("ALERT_COOLDOWN_MIN", 45),
        dry_run=_b("DRY_RUN", True),
        master_interval=_i("MASTER_INTERVAL_SEC", 30),
        vote_min=_f("VOTE_MIN_SCORE", 60),
        startup_message=_b("STARTUP_MESSAGE", True),
        min_atr_pct=_f("MIN_ATR_PCT", 0.3),
        stop_atr=_f("STOP_ATR_MULT", 1.5),
        min_risk_atr=_f("MIN_RISK_ATR", 0.5),
        max_risk_atr=_f("MAX_RISK_ATR", 3.0),
        tp1_r=_f("TP1_R", 1.5),
        tp1_pct=_f("TP1_PCT", 50) / 100.0,
        tp2_r=_f("TP2_R", 4.0),
        be_r=_f("BREAKEVEN_R", 1.0),
        trail_atr=_f("TRAIL_ATR", 2.0),
        adapt_points=_f("ADAPT_POINTS", 4),
        only_crypto=_b("ONLY_CRYPTO", True),
        cache_ttl=_i("CACHE_TTL_SEC", 45),
        track_signals=_b("TRACK_SIGNALS", True),
        max_hold_bars=_i("MAX_HOLD_BARS", 48),
        max_alerts_day=_i("MAX_ALERTS_DAY", 8),
        max_day_loss_r=_f("MAX_DAY_LOSS_R", 3.0),
        max_streak=_i("MAX_LOSS_STREAK", 3),
        pause_bars=_i("PAUSE_BARS", 48),
    )


def tf_seconds(tf: str) -> int:
    unit = tf[-1].lower()
    try:
        n = int(tf[:-1])
    except ValueError:
        return 300
    return n * {"m": 60, "h": 3600, "d": 86400, "w": 604800}.get(unit, 60)
